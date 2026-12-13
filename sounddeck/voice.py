"""语音识别触发：Vosk 离线识别（中文小模型）+ sounddevice 采集，说出某个声音的「语音触发词」即播放。
模型查找顺序：exe 旁 models\\ → 开发目录 models\\ → %APPDATA%\\SoundDeck\\models\\ → 自动下载（约 42MB）。"""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable, Optional

from . import logs

MODEL_NAME = "vosk-model-small-cn-0.22"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
SAMPLE_RATE = 16000


def model_dirs() -> list[Path]:
    cands = []
    if getattr(sys, "frozen", False):
        cands.append(Path(sys.executable).parent / "models" / MODEL_NAME)
    else:
        cands.append(Path(__file__).resolve().parent.parent / "models" / MODEL_NAME)
    cands.append(Path(os.environ.get("APPDATA") or Path.home()) / "SoundDeck" / "models" / MODEL_NAME)
    return cands


def find_model() -> Optional[Path]:
    for d in model_dirs():
        if (d / "am" / "final.mdl").exists() or (d / "conf" / "model.conf").exists():
            return d
    return None


def download_model(on_progress: Optional[Callable[[int], None]] = None) -> Path:
    """下载并解压到 %APPDATA%\\SoundDeck\\models\\<MODEL_NAME>，返回模型目录。"""
    dest_root = model_dirs()[-1].parent
    dest_root.mkdir(parents=True, exist_ok=True)
    dest = dest_root / MODEL_NAME
    zip_path = dest_root / f"{MODEL_NAME}.zip"
    tmp = zip_path.with_suffix(".part")
    req = urllib.request.Request(MODEL_URL, headers={"User-Agent": "SoundDeck"})
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as f:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = resp.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if on_progress and total:
                on_progress(int(done * 100 / total))
    tmp.replace(zip_path)
    with zipfile.ZipFile(zip_path) as z:
        for member in z.infolist():
            parts = Path(member.filename).parts
            if not parts or parts[0] != MODEL_NAME:
                continue  # 压缩包内顶层目录即 MODEL_NAME，解压到 dest
            target = dest_root.joinpath(*parts)
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(member))
    zip_path.unlink(missing_ok=True)
    logs.info("语音模型已下载到 %s", dest)
    return dest


_norm_re = re.compile(r"[\s，。！？、,.!?]+")


def norm(s: str) -> str:
    return _norm_re.sub("", (s or "")).lower()


class VoiceTrigger:
    """后台线程：持续识别麦克风输入，命中触发词即播放。"""

    def __init__(self, app) -> None:
        self.app = app
        self.thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self.last_text = ""
        self.last_hit: dict = {}
        self.status = "off"  # off | starting | listening | error | downloading
        self.error = ""
        self.download_progress = 0
        self._last_fire: dict[str, float] = {}

    # ---------- 配置 ----------
    def cfg(self) -> dict:
        return self.app.lib.settings.setdefault("voice", {})

    def enabled(self) -> bool:
        return bool(self.cfg().get("enabled"))

    def set_enabled(self, on: bool) -> dict:
        self.cfg()["enabled"] = bool(on)
        self.app.lib.save()
        self.apply()
        return self.state()

    def apply(self) -> None:
        if self.enabled() and (self.thread is None or not self.thread.is_alive()):
            self.start()
        elif not self.enabled():
            self.stop()

    def restart(self) -> None:
        """设备 / 参数变更后重开采集线程：先等旧线程真正退出，避免 apply() 误判仍在运行而不重启。"""
        self.stop()
        t = self.thread
        if t and t.is_alive():
            t.join(timeout=3)
        self.thread = None
        self.status = "off"
        self.apply()

    # ---------- 运行 ----------
    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self._stop.clear()
        self.thread = threading.Thread(target=self._run, daemon=True, name="sd-voice")
        self.thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _emit(self, data: dict) -> None:
        try:
            self.app.engine.emit("voice", data)
        except Exception:
            pass

    def _run(self) -> None:
        try:
            import sounddevice as sd
            from vosk import KaldiRecognizer, Model, SetLogLevel

            SetLogLevel(-1)
            model_dir = find_model()
            if not model_dir:
                self.status, self.download_progress = "downloading", 0
                self._emit({"status": self.status})
                model_dir = download_model(lambda p: setattr(self, "download_progress", p))
            self.status = "starting"
            model = Model(str(model_dir))
            rec = KaldiRecognizer(model, SAMPLE_RATE)
            rec.SetWords(False)
            dev = self._device_index(sd)
            self.status = "listening"
            self.error = ""
            self._emit({"status": self.status})
            logs.info("语音识别已启动 model=%s device=%s", model_dir, dev)
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16", blocksize=4000, device=dev) as stream:
                while not self._stop.is_set():
                    data, _ = stream.read(4000)
                    if rec.AcceptWaveform(bytes(data)):
                        text = json.loads(rec.Result()).get("text", "")
                        if text:
                            self._on_text(text)
            self.status = "off"
        except Exception as exc:
            self.status, self.error = "error", f"{type(exc).__name__}: {exc}"
            logs.error("语音识别失败", exc)
            self._emit({"status": "error", "error": self.error})

    def _device_index(self, sd) -> Optional[int]:
        name = self.cfg().get("device")
        if not name:
            return None
        try:
            for i, d in enumerate(sd.query_devices()):
                if d.get("max_input_channels", 0) > 0 and d.get("name") == name:
                    return i
        except Exception:
            pass
        return None

    def devices(self) -> list[dict]:
        try:
            import sounddevice as sd

            default_in = sd.default.device[1] if sd.default.device else None
            return [{"index": i, "name": d["name"], "default": i == default_in} for i, d in enumerate(sd.query_devices()) if d.get("max_input_channels", 0) > 0]
        except Exception as exc:
            logs.warn("枚举录音设备失败: %s", exc)
            return []

    def _on_text(self, text: str) -> None:
        self.last_text = text
        t = norm(text)
        cooldown = float(self.cfg().get("cooldown", 2) or 2)
        mode = self.cfg().get("mode") or "both"
        hit = None
        now = time.time()
        for s in self.app.lib.data.get("sounds", []):
            trig = s.get("voiceTrigger")
            if not trig or s.get("missing"):
                continue
            if any(norm(w) and norm(w) in t for w in str(trig).replace("，", ",").split(",")):
                if now - self._last_fire.get(s["id"], 0) < cooldown:
                    continue
                self._last_fire[s["id"]] = now
                hit = {"id": s["id"], "title": s["title"], "trigger": trig}
                break
        self.last_hit = hit or {}
        self._emit({"text": text, "hit": hit, "status": self.status})
        # 旁路分流到独立的语音按键规则（与声音触发词隔离，不影响既有播放）
        try:
            self.app.vk.on_text(text)
        except Exception as exc:
            logs.warn("语音按键分流异常: %s", exc)
        if hit:
            logs.info("语音触发播放 %s（%s）", hit["title"], text)
            s = self.app.lib.sound(hit["id"])
            if s:
                threading.Thread(target=self.app.engine.play_sound, args=(s, mode, "voice"), daemon=True, name="sd-voice-play").start()

    # ---------- 状态 ----------
    def state(self) -> dict:
        m = find_model()
        return {
            "enabled": self.enabled(), "status": self.status, "error": self.error, "lastText": self.last_text, "lastHit": self.last_hit,
            "model": {"found": bool(m), "path": str(m) if m else None, "name": MODEL_NAME, "downloadProgress": self.download_progress},
            "device": self.cfg().get("device"), "mode": self.cfg().get("mode") or "both", "cooldown": float(self.cfg().get("cooldown", 2) or 2), "devices": self.devices(),
            "triggers": [{"id": s["id"], "title": s["title"], "trigger": s.get("voiceTrigger")} for s in self.app.lib.data.get("sounds", []) if s.get("voiceTrigger")],
        }
