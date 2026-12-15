"""播放引擎：多设备输出、播放模式、队列/连播、响度归一化、录音、TTS。"""

from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from . import media
from .bass import (
    BASS_MIXER_CHAN_PAUSE,
    BASS_MIXER_NORAMPIN,
    BASS_MIXER_END,
    BASS_POS_BYTE,
    BASS_STREAM_DECODE,
    BASS_SAMPLE_FLOAT,
    BASS_ATTRIB_VOL,
    BassError,
    LoopbackRecorder,
    WasapiOutput,
    get_bass,
)
from .library import Library
from .loudness import gain_for, measure_lufs, peak_dbfs
from .mic_meter import MicLevelMeter

MIC_HINTS = ("cable input", "cable in", "vb-audio", "voicemod", "voicemeeter", "virtual mic", "steam streaming microphone", "nvidia", "sonar")


def _seg_num(v) -> Optional[float]:
    """把片段区间字段解析为非负浮点；空值/非法值返回 None。"""
    try:
        if v is None or v == "":
            return None
        return float(v)
    except (TypeError, ValueError):
        return None


# ---------- 编辑器纯函数（numpy） ----------
def _frame_rms_db(arr, sr: int, ch: int, win_ms: float = 20.0) -> "np.ndarray":
    import numpy as np

    n = max(1, int(sr * win_ms / 1000)) * ch
    frames = len(arr) // n
    if frames == 0:
        return np.zeros(0, dtype=np.float32)
    rms = np.sqrt(np.mean(arr[: frames * n].reshape(frames, n).astype(np.float64) ** 2, axis=1))
    return (20 * np.log10(np.maximum(rms, 1e-9))).astype(np.float32)


def _remove_silence(arr, sr: int, ch: int, threshold_db: float, min_ms: float, pad_ms: float, edges_only: bool):
    """去掉静音：edges_only 只裁首尾；否则去掉中间 ≥ min_ms 的静音段，每段保留 pad_ms 过渡。"""
    import numpy as np

    if len(arr) == 0:
        return arr
    db = _frame_rms_db(arr, sr, ch)
    frame = max(1, int(sr * 0.02)) * ch
    pad = int(sr * pad_ms / 1000) * ch
    loud = np.where(db > threshold_db)[0]
    if len(loud) == 0:
        return arr[:0]
    a, b = loud[0] * frame, min(len(arr), (loud[-1] + 1) * frame)
    a, b = max(0, a - pad), min(len(arr), b + pad)
    arr = arr[a:b]
    if edges_only:
        return arr
    silent = db[a // frame: (b + frame - 1) // frame] <= threshold_db
    out, i, min_frames = [], 0, max(1, int(min_ms / 20))
    # 以帧为单位扫描：静音段长度 ≥ min_frames 时只保留首尾 pad 帧
    keep = np.ones(len(silent), dtype=bool)
    n = len(silent)
    while i < n:
        if silent[i]:
            j = i
            while j < n and silent[j]:
                j += 1
            if j - i >= min_frames:
                keep[i + pad // frame: j - pad // frame] = False
            i = j
        else:
            i += 1
    idx = np.repeat(keep, frame)
    idx = np.concatenate([idx, np.ones(len(arr) - len(idx), dtype=bool)])
    return arr[idx]


def _to_channels(arr, ch_from: int, ch_to: int):
    import numpy as np

    if ch_from == ch_to or ch_from < 1 or ch_to < 1:
        return arr
    a = arr[: len(arr) - len(arr) % ch_from].reshape(-1, ch_from)
    if ch_to == 1:
        return a.mean(axis=1).astype(np.float32)
    if ch_from == 1:
        return np.repeat(a, ch_to, axis=1).reshape(-1).astype(np.float32)
    out = np.zeros((len(a), ch_to), dtype=np.float32)
    for c in range(ch_to):
        out[:, c] = a[:, c % ch_from]
    return out.reshape(-1)


def _resample_to(arr, sr_from: int, sr_to: int, ch: int):
    """线性插值重采样（按声道逐帧）。"""
    import numpy as np

    if sr_from == sr_to or len(arr) == 0:
        return arr
    ch = max(1, ch)
    a = arr[: len(arr) - len(arr) % ch].reshape(-1, ch)
    n_out = int(len(a) * sr_to / sr_from)
    x_old = np.linspace(0, 1, len(a), endpoint=False)
    x_new = np.linspace(0, 1, n_out, endpoint=False)
    out = np.empty((n_out, ch), dtype=np.float32)
    for c in range(ch):
        out[:, c] = np.interp(x_new, x_old, a[:, c])
    return out.reshape(-1)


class Engine:
    def __init__(self, lib: Library) -> None:
        self.lib = lib
        self.bass = get_bass()
        self.lock = threading.RLock()
        self.events: list[Callable[[str, dict], None]] = []
        # 必须 FLOAT：WASAPI 回调按 float32 交付给设备（BASSWASAPI AUTOFORMAT 负责转为设备格式）；
        # 若建成 16-bit mixer，会把 16-bit 字节当作 float 写入设备 → 静音/噪声。
        self.mixer = self.bass.mix.BASS_Mixer_StreamCreate(48000, 2, BASS_STREAM_DECODE | BASS_SAMPLE_FLOAT)
        self.outputs: dict[str, WasapiOutput] = {}
        self.split: dict[str, int] = {}
        self.devices: list[dict] = []
        # 设备枚举 TTL 缓存：避免每次打开设置/刷新都重复枚举音频设备（枚举开销偏高）
        self._dev_cache_ts = 0.0
        self._dev_cache: Optional[list[dict]] = None
        self._DEV_TTL = 10.0
        self._last_state_sig = ""
        self.recorders: list = []
        self.dec = 0
        self.current: Optional[dict] = None
        self.current_mode = "both"
        self.started_by = "ui"
        self.paused = False
        self.ended_at = 0.0
        self.recording: Optional[dict] = None
        self._recorder = None
        self._norm_cache: dict[str, tuple[float, float, float]] = {}
        self._norm_file = self.lib.data_dir / "loudness.json"
        self._load_norm_cache()
        self._prepaging: set[str] = set()
        self.autokeys = None  # 由 app 注入
        self.mic_meter = MicLevelMeter()  # 设置页麦克风测试电平表
        self.status = "stopped"
        self._stop_flag = False
        self._seg_end: Optional[float] = None  # 当前片段区间结束秒（None = 整段）
        # 播放队列 / 任务流 / 试听
        self.queue: list[str] = []  # 声音 id 列表（接下来播放）
        self._queue_mode: Optional[str] = None
        self._queue_by = "ui"
        self.workflow: Optional[dict] = None  # 正在运行的任务流 {id,name,step,steps}
        self._wf_token = 0
        self._preview_stop = threading.Event()
        self._preview_thread: Optional[threading.Thread] = None
        self._fading: list[tuple[int, float]] = []  # 正在淡出的 (dec, 到期时间)
        self._wf_cache: dict[tuple[str, int], list[float]] = {}
        self._wf_file = self.lib.data_dir / "waveform.json"
        self._wf_dirty = 0
        self._wf_last_save = 0.0
        self._wf_sem = threading.Semaphore(2)  # 并发波形解码上限：避免列表刷新时几十个线程同时解码
        self._load_wf_cache()
        self._mic_muted_for_rec = False
        self.mic_muted = False
        self._monitor = threading.Thread(target=self._monitor_loop, daemon=True, name="sd-monitor")
        self._monitor.start()
        self.refresh_devices()

    # ---------- 事件 ----------
    def on_event(self, cb: Callable[[str, dict], None]) -> None:
        self.events.append(cb)

    def emit(self, event: str, data: Optional[dict] = None) -> None:
        for cb in list(self.events):
            try:
                cb(event, data or {})
            except Exception:
                pass

    # ---------- 设备 ----------
    def refresh_devices(self, force: bool = False) -> None:
        """刷新音频设备列表；10 秒 TTL 内复用缓存，force 强制重新枚举。"""
        now = time.time()
        if not force and self._dev_cache is not None and now - self._dev_cache_ts < self._DEV_TTL:
            self.devices = self._dev_cache
            return
        self.devices = self.bass.wasapi_devices()
        self._dev_cache = self.devices
        self._dev_cache_ts = now

    def _pick_devices(self) -> tuple[Optional[dict], Optional[dict]]:
        s = self.lib.settings
        plays = self.bass.playback_devices(self.devices)
        spk = next((d for d in plays if d["id"] == s.get("speaker_device")), None)
        if spk is None:
            spk = next((d for d in plays if d["default"]), plays[0] if plays else None)
        mic = None
        want = (s.get("mic_device") or "").lower()
        for d in plays:
            if want and d["id"].lower() == want:
                mic = d
                break
        if mic is None and not want:
            # 优先精确的「CABLE Input」，排除 8ch/16ch 等多通道变体，其次其他虚拟声卡
            cands = [d for d in plays if any(h in d["name"].lower() for h in MIC_HINTS)]
            cands.sort(key=lambda d: (0 if "cable input" in d["name"].lower() and "ch" not in d["name"].lower() else 1, len(d["name"])))
            mic = cands[0] if cands else None
        return spk, mic

    def _pick_extra_mics(self, primary: Optional[dict]) -> list[dict]:
        """多虚拟麦：settings.mic_devices 中勾选的其他输出设备（去重、排除主麦与扬声器）。"""
        s = self.lib.settings
        plays = self.bass.playback_devices(self.devices)
        out = []
        seen = {(primary or {}).get("id", "").lower()}
        for did in s.get("mic_devices") or []:
            d = next((x for x in plays if x["id"].lower() == str(did).lower()), None)
            if d and d["id"].lower() not in seen:
                seen.add(d["id"].lower())
                out.append(d)
        return out

    def configure_outputs(self) -> dict:
        """根据设置（重新）初始化扬声器/虚拟麦克风（可多路）输出。返回实际使用的设备。"""
        with self.lock:
            spk, mic = self._pick_devices()
            want = {}
            if spk:
                want["speakers"] = spk
            if mic:
                want["mic"] = mic
            for i, extra in enumerate(self._pick_extra_mics(mic), start=2):
                want[f"mic{i}"] = extra
            # 释放不再需要的
            for name in list(self.outputs):
                if name not in want or self.outputs[name].device != want[name]["index"]:
                    try:
                        self.outputs[name].stop()
                        self.outputs[name].free()
                    except Exception:
                        pass
                    self.outputs.pop(name, None)
                    self.split.pop(name, None)
            for name, dev in want.items():
                if name in self.outputs:
                    continue
                split = self.bass.mix.BASS_Split_StreamCreate(self.mixer, BASS_STREAM_DECODE, None)
                out = WasapiOutput(self.bass, dev["index"], split, 0)
                out.measure = name == "speakers"
                try:
                    out.init()
                    out.start()
                except BassError as exc:
                    self.emit("error", {"message": f"初始化音频设备失败：{dev['name']}（{exc}）"})
                    continue
                self.outputs[name] = out
                self.split[name] = split
            self.apply_volumes()
            return {
                "speakers": spk["name"] if spk else None,
                "mic": mic["name"] if mic else None,
                "mic_available": mic is not None,
                "mics": [want[k]["name"] for k in want if k.startswith("mic")],
                "devices": [{"id": d["id"], "name": d["name"], "default": d["default"]} for d in self.bass.playback_devices(self.devices)],
                "all": self.devices,
            }

    def _mic_gain(self) -> float:
        s = self.lib.settings
        boost = 10 ** (float(s.get("mic_boost_db", 0.0)) / 20.0)
        return min(4.0, float(s.get("mic_volume", 1.0)) * boost)

    def apply_volumes(self) -> None:
        s = self.lib.settings
        if "speakers" in self.split:
            self.bass.set_volume(self.split["speakers"], float(s.get("speaker_volume", 1.0)))
        if self._mic_muted_for_rec or self.mic_muted:
            return
        for name, split in self.split.items():
            if name.startswith("mic"):
                self.bass.set_volume(split, self._mic_gain())

    def set_mic_muted(self, muted: bool) -> None:
        """回环录音「只录系统声音」时临时屏蔽麦克风输出。"""
        self._mic_muted_for_rec = muted
        self._apply_mic_mute()

    def set_user_mic_muted(self, muted: bool) -> None:
        """用户手动静音麦克风输出（遥控端「麦克风」按钮），与录音屏蔽相互独立。"""
        self.mic_muted = bool(muted)
        self._apply_mic_mute()

    def _apply_mic_mute(self) -> None:
        muted = self._mic_muted_for_rec or self.mic_muted
        for name, split in self.split.items():
            if name.startswith("mic"):
                self.bass.set_volume(split, 0.0 if muted else self._mic_gain())

    def set_speaker_volume(self, v: float) -> None:
        self.lib.settings["speaker_volume"] = max(0.0, min(1.0, v))
        self.apply_volumes()

    def set_mic_volume(self, v: float) -> None:
        self.lib.settings["mic_volume"] = max(0.0, min(1.0, v))
        self.apply_volumes()

    # ---------- 响度归一化 ----------
    def _analyzed_path(self, sound: dict) -> str:
        return media.cached_audio(sound["path"]) or sound["path"]

    def _load_norm_cache(self) -> None:
        """启动时从磁盘恢复响度缓存，免重启重算；条目以 mtime 校验，失效会自动刷新。"""
        try:
            raw = json.loads(self._norm_file.read_text(encoding="utf-8"))
            for k, v in raw.items():
                if isinstance(v, list) and len(v) == 2:
                    self._norm_cache[k] = (float(v[0]), float(v[1]), float("-inf"))
                elif isinstance(v, list) and len(v) == 3:
                    self._norm_cache[k] = (float(v[0]), float(v[1]), float(v[2]))
        except Exception:
            pass

    def _save_norm_cache(self) -> None:
        """把响度缓存落盘；条目过多时按 mtime 保留最近的，避免缓存无限膨胀。"""
        try:
            if len(self._norm_cache) > 2000:
                items = sorted(self._norm_cache.items(), key=lambda kv: kv[1][0], reverse=True)[:2000]
                self._norm_cache = dict(items)
            data = {k: [mt, l, p] for k, (mt, l, p) in self._norm_cache.items()}
            self._norm_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    def _load_wf_cache(self) -> None:
        """启动时从磁盘恢复波形峰值缓存，避免每次重启都整段解码全部音频（冷启动卡顿主因）。"""
        try:
            raw = json.loads(self._wf_file.read_text(encoding="utf-8"))
            for k, v in (raw or {}).items():
                if isinstance(v, list) and len(v) == 2 and isinstance(v[1], list):
                    points_s, _, path = k.partition("|")
                    self._wf_cache[(path, int(points_s))] = (int(v[0]), v[1])
        except Exception:
            pass

    def _save_wf_cache(self, force: bool = False) -> None:
        """波形缓存落盘；按脏条目数 / 时间节流，避免每算一条都同步写文件。"""
        now = time.time()
        if not force and self._wf_dirty < 20 and now - self._wf_last_save < 5.0:
            return
        try:
            if len(self._wf_cache) > 2000:
                for _ in range(len(self._wf_cache) - 2000):
                    self._wf_cache.pop(next(iter(self._wf_cache)))
            data = {f"{points}|{path}": [mt, peaks] for (path, points), (mt, peaks) in self._wf_cache.items()}
            self._wf_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            self._wf_dirty = 0
            self._wf_last_save = now
        except Exception:
            pass

    def loudness_of(self, path: str, whole: bool = True) -> float:
        key = os.path.normcase(path)
        try:
            mt = os.stat(path).st_mtime
        except OSError:
            return -23.0
        cached = self._norm_cache.get(key)
        if cached and cached[0] == mt:
            return cached[1]
        try:
            if whole:
                pcm, sr, ch = self.bass.decode_all(path)
            else:
                pcm, sr, ch = self.bass.decode_range(path, 0, 6)
            lufs = measure_lufs(pcm, sr, ch)
            peak = peak_dbfs(pcm)
        except Exception:
            return -23.0
        with self.lock:
            self._norm_cache[key] = (mt, lufs, peak)
        self._save_norm_cache()
        return lufs

    def _norm_gain(self, sound: dict) -> float:
        n = self.lib.settings.get("normalization", {})
        if not n.get("enabled", True):
            return 1.0
        target = n.get("voice_lufs") if n.get("voice_lufs") is not None else n.get("target_lufs", -23.0)
        path = self._analyzed_path(sound)
        cached = self._norm_cache.get(os.path.normcase(path))
        lufs = cached[1] if cached else self.loudness_of(path, whole=not n.get("dynamic", True))
        cached = self._norm_cache.get(os.path.normcase(path))
        peak = cached[2] if cached and len(cached) > 2 else float("-inf")
        return self._peak_cap_gain(gain_for(lufs, target), peak)

    def _refine_loudness(self, sound: dict) -> None:
        path = self._analyzed_path(sound)
        if os.path.normcase(path) in self._norm_cache:
            return
        threading.Thread(target=self.loudness_of, args=(path, True), daemon=True, name="sd-loudness").start()

    def _norm_target(self) -> float:
        n = self.lib.settings.get("normalization", {})
        return n.get("voice_lufs") if n.get("voice_lufs") is not None else n.get("target_lufs", -23.0)

    def _peak_cap_gain(self, rms_gain: float, peak_db: float) -> float:
        """按素材真实峰值回拉增益，保证增益后峰值不越过安全顶（0.9），避免归一化只按响度把瞬态推成削波。"""
        if peak_db is not None and math.isfinite(peak_db) and peak_db > -120:
            peak_lin = 10.0 ** (peak_db / 20.0)
            if peak_lin > 0:
                rms_gain = min(rms_gain, 0.9 / peak_lin)
        return max(0.0, min(2.5, rms_gain))

    def _norm_gain_cached(self, sound: dict) -> float:
        """只读缓存的归一化增益；无缓存返回 1.0（不触发任何同步解码）。"""
        n = self.lib.settings.get("normalization", {})
        if not n.get("enabled", True):
            return 1.0
        cached = self._norm_cache.get(os.path.normcase(self._analyzed_path(sound)))
        if not cached:
            return 1.0
        peak = cached[2] if len(cached) > 2 else float("-inf")
        return self._peak_cap_gain(gain_for(cached[1], self._norm_target()), peak)

    def _refine_gain_async(self, sound: dict, dec: int, vol_factor: float) -> None:
        """后台整文件分析响度，完成后若该解码器仍在播放则平滑调整音量（不阻塞播放/暂停）。"""
        n = self.lib.settings.get("normalization", {})
        if not n.get("enabled", True):
            return
        path = self._analyzed_path(sound)
        if os.path.normcase(path) in self._norm_cache:
            return

        def work() -> None:
            try:
                lufs = self.loudness_of(path, True)
                cached = self._norm_cache.get(os.path.normcase(path))
                peak = cached[2] if cached and len(cached) > 2 else float("-inf")
                g = self._peak_cap_gain(gain_for(lufs, self._norm_target()) * vol_factor, peak)
                with self.lock:
                    if self.dec == dec and self.status in ("playing", "paused"):
                        # 平滑过渡到分析后的增益，避免播放中途音量硬跳产生咔哒声。
                        self.bass.slide_volume(dec, g, 180)
                        self._dec_gain = g
            except Exception:
                pass

        threading.Thread(target=work, daemon=True, name="sd-gain").start()

    # ---------- 播放 ----------
    def _playable_path(self, sound: dict) -> Optional[str]:
        path = sound["path"]
        if not media.needs_transcode(path):
            return path
        return media.cached_audio(path)

    def play_sound(self, sound: dict, mode: Optional[str] = None, by: str = "ui") -> None:
        """播放。mode: both|speakers|mic；by: ui|hotkey|remote。"""
        mode = mode or sound.get("playMode") or self.lib.settings.get("play_mode", "both")
        if mode == "mic" and not any(k.startswith("mic") for k in self.outputs):
            mode = "speakers"
        if mode != "speakers":
            self._maybe_voice_cue(by)
        path = self._playable_path(sound)
        if path is None:
            self.emit("preparing", {"soundId": sound["id"], "title": sound["title"]})
            key = sound["id"]
            if key in self._prepaging:
                return
            self._prepaging.add(key)

            def prep() -> None:
                try:
                    media.transcode_to_cache(sound["path"])
                    self._prepaging.discard(key)
                    self.play_sound(sound, mode, by)
                except Exception as exc:
                    self._prepaging.discard(key)
                    self.emit("error", {"message": f"无法播放「{sound['title']}」：{exc}"})

            threading.Thread(target=prep, daemon=True, name="sd-prep").start()
            return
        if not Path(path).exists():
            sound["missing"] = True
            self.emit("error", {"message": f"文件不存在：{sound['path']}"})
            return
        with self.lock:
            self._fade_out_stop()
            try:
                # prescan=False：跳过整文件预扫描（VBR  seek 表），播放立即开始；
                # 旧版每次播放都同步读全文件+PRESCAN，大音乐文件会卡住播放/暂停数百毫秒到数秒。
                dec = self.bass.create_decoder(path, prescan=False)
            except BassError as exc:
                self.emit("error", {"message": f"无法解码「{sound['title']}」：{exc}"})
                return
            # 响度归一化只用缓存值，无缓存先按原音量播放，后台分析完成后再平滑调整，
            # 绝不把同步解码放在播放路径/锁内（这是播放卡顿的主因之一）。
            vol_factor = 1.0
            sv = sound.get("volume")
            if isinstance(sv, (int, float)):
                vol_factor = max(0.0, min(1.5, float(sv)))
            gain = self._norm_gain_cached(sound) * vol_factor if mode != "speakers" else vol_factor
            # 增益封顶：响度归一化只按 RMS 拉抬，不看瞬态峰值；过高增益会把峰值推过 0 dBFS 削成爆音。
            gain = max(0.0, min(2.5, gain))
            self.bass.set_volume(dec, gain)
            if mode != "speakers":
                self._refine_gain_async(sound, dec, vol_factor)
            self.bass.mix.BASS_Mixer_StreamAddChannel(self.mixer, dec, BASS_MIXER_NORAMPIN)
            fade_in = int(self.lib.settings.get("fade_in_ms", 0) or 0)
            if fade_in > 0:
                self.bass.set_volume(dec, 0.0)
                self.bass.slide_volume(dec, gain, fade_in)
            self.dec = dec
            # 片段区间：跳到起点，到终点自动停止；下次播放沿用该区间
            seg_start = _seg_num(sound.get("startSec"))
            seg_end = _seg_num(sound.get("endSec"))
            if seg_start and seg_start > 0:
                self._set_pos(seg_start)
            self._seg_end = seg_end if seg_end and seg_end > 0 else None
            self._dec_gain = gain
            self.current = sound
            self.current_mode = mode
            self.started_by = by
            self.paused = False
            self.status = "playing"
            self._pause_offset_ms = 0.0
            self._pause_at_ms = 0.0
            self._seek_pos_s = 0.0
            self._seek_base_bytes = {}
            for o in self.outputs.values():
                o.fed_bytes = 0
                o.guard.reset()  # 新声音重新开启启动淡入，兜住开头瞬态爆响
            sound["missing"] = False
            self.lib.bump_play(sound["id"])
            self.lib.add_history(sound["id"], by)
        self.emit("sound_started", {"sound": sound, "mode": mode, "by": by, "durationMs": self.duration_ms()})
        self.emit("state", self.state())
        if self.autokeys and mode != "speakers":
            self.autokeys.on_play_started(by in ("hotkey", "remote", "voice"), mode)

    def _maybe_voice_cue(self, by: str) -> None:
        """Auto Keys 生效（即将替用户按下 PTT）且开启了「语音激活提示音」时，先向麦克风播放提示音。"""
        vas = self.lib.settings.get("voice_activation_sound", {})
        if not vas.get("enabled") or not vas.get("path") or not self.autokeys:
            return
        try:
            by_hotkey = by in ("hotkey", "remote", "voice")
            rules = [r for r in self.autokeys._rules() if self.autokeys._rule_applies(r, by_hotkey)]
            if rules:
                self.play_voice_activation()
        except Exception:
            pass

    def play_voice_activation(self) -> None:
        vas = self.lib.settings.get("voice_activation_sound", {})
        if not vas.get("enabled") or not vas.get("path") or "mic" not in self.outputs:
            return
        p = vas["path"]
        if not Path(p).exists():
            return
        try:
            with self.lock:
                dec = self.bass.create_decoder(p)
                self.bass.set_volume(dec, 1.0)
                self.bass.mix.BASS_Mixer_StreamAddChannel(self.mixer, dec, BASS_MIXER_NORAMPIN)
                # 仅麦克风：临时静音扬声器分流
                spk = self.split.get("speakers")
                if spk:
                    self.bass.set_volume(spk, 0.0)
                t0 = time.time()
                while time.time() - t0 < 1.5:
                    if self.bass.mix.BASS_Mixer_ChannelIsActive(dec) == 0:
                        break
                    time.sleep(0.02)
                self.bass.set_volume(spk, float(self.lib.settings.get("speaker_volume", 1.0))) if spk else None
                self.bass.release_mixer_source(self.mixer, dec)
        except BassError:
            pass

    def _fade_out_stop(self) -> None:
        """带淡出地移除当前解码器（需持有 lock）。淡出期间旧声音与新声音短暂重叠，形成平滑过渡。"""
        dec = self.dec
        if not dec:
            return
        fo = int(self.lib.settings.get("fade_out_ms", 150) or 0)
        if fo <= 0 or self.paused or self.status != "playing":
            self.bass.release_mixer_source(self.mixer, dec)
        else:
            try:
                self.bass.slide_volume(dec, 0.0, fo)
                self._fading.append((dec, time.time() + fo / 1000.0 + 0.05))
            except Exception:
                pass
        self.dec = 0

    def _reap_fading(self) -> None:
        if not self._fading:
            return
        now = time.time()
        keep = []
        for dec, until in self._fading:
            if now >= until:
                self.bass.release_mixer_source(self.mixer, dec)
            else:
                keep.append((dec, until))
        self._fading = keep

    def stop_internal(self, silent: bool = False, fade: bool = True) -> None:
        with self.lock:
            if self.dec:
                if fade:
                    self._fade_out_stop()
                else:
                    dec, self.dec = self.dec, 0
                    self.bass.release_mixer_source(self.mixer, dec)
            was_playing = self.status in ("playing", "paused")
            self.current = None
            self.status = "stopped"
            self.paused = False
        if was_playing and not silent and self.autokeys:
            self.autokeys.on_playback_ended()

    def stop(self, by: str = "ui") -> None:
        self.stop_internal()
        self.emit("state", self.state())

    def stop_all(self, by: str = "ui") -> None:
        """立即停止，包括淡出中的与队列、任务流。"""
        with self.lock:
            for dec, _ in self._fading:
                self.bass.release_mixer_source(self.mixer, dec)
            self._fading = []
        self.queue.clear()
        self.workflow_stop()
        self.stop_internal(fade=False)
        self.emit("state", self.state())

    def forget_sounds(self, ids) -> None:
        """声音被删除后的联动清理：正在播放的立刻停止、从队列移除、清掉响度/波形缓存。"""
        ids = set(ids)
        if not ids:
            return
        cur = self.current or {}
        if cur.get("id") in ids:
            self.queue = [x for x in self.queue if x not in ids]
            self.stop_internal(fade=False)
            self.emit("state", self.state())
        else:
            self.queue = [x for x in self.queue if x not in ids]
        # 缓存按路径键，直接整体清空（量小、重算便宜）
        self._norm_cache.clear()
        self._save_norm_cache()
        self._wf_cache.clear()
        self._save_wf_cache(force=True)

    def pause(self) -> None:
        with self.lock:
            if self.dec and not self.paused:
                # BASSMIX 对 DECODE 流 mixer 的源通道，ChannelFlags 的 PAUSE 位不被接受（置不上、
                # 声音不停）。官方推荐做法：从 mixer 移除源通道实现暂停，decoder 与播放位置保留，
                # 恢复时再挂回即可从原位继续。
                self.bass.mix.BASS_Mixer_ChannelRemove(self.dec)
                self.paused = True
                self.status = "paused"
        if self.autokeys:
            self.autokeys.on_playback_ended()
        self.emit("state", self.state())

    def resume(self, mode: Optional[str] = None) -> None:
        with self.lock:
            if self.dec and self.paused:
                self.bass.mix.BASS_Mixer_StreamAddChannel(self.mixer, self.dec, BASS_MIXER_NORAMPIN)
                self.paused = False
                self.status = "playing"
                if mode:
                    self.current_mode = mode
        if self.autokeys and self.current_mode != "speakers":
            self.autokeys.on_play_started(False, self.current_mode)
        self.emit("state", self.state())

    def toggle_pause(self) -> None:
        if self.status == "paused":
            self.resume()
        elif self.status == "playing":
            self.pause()
        elif self.current is None and self.lib.recent(1):
            self.play_sound(self.lib.recent(1)[0])

    def seek(self, ms: float) -> None:
        with self.lock:
            if self.dec:
                self._set_pos(max(0.0, ms / 1000.0))
        self.emit("state", self.state())

    def jump(self, ms: float) -> None:
        with self.lock:
            if self.dec:
                pos = self.bass.get_position_s(self.dec) + ms / 1000.0
                self._set_pos(max(0.0, pos))
        self.emit("state", self.state())

    def _set_pos(self, pos_s: float) -> None:
        """定位解码器（经 mixer，支持后退），并同步进度估算基线。"""
        dur = self.bass.get_length_s(self.dec)
        pos_s = min(pos_s, dur) if dur > 0 else pos_s
        self.bass.mixer_set_position_s(self.dec, pos_s)
        self._seek_pos_s = pos_s
        self._seek_base_bytes = {k: o.fed_bytes for k, o in self.outputs.items()}

    def _pos_channel(self) -> int:
        """以扬声器分流（实际听到的位置）为准，其次麦克风分流，最后解码器。"""
        return self.split.get("speakers") or self.split.get("mic") or self.dec

    def position_ms(self) -> float:
        """按实际推送到 WASAPI 的字节数估算（48k / 2ch / float32），扣除设备缓冲延迟。"""
        out = self.outputs.get("speakers") or self.outputs.get("mic")
        if out is not None and self.dec:
            fed = out.fed_bytes - self._seek_base_bytes.get("speakers" if "speakers" in self.outputs else "mic", 0)
            played = self._seek_pos_s + fed / (48000 * 2 * 4) - 0.1
            return max(0.0, played) * 1000.0
        return 0.0

    def duration_ms(self) -> float:
        if not self.dec:
            return 0.0
        return self.bass.get_length_s(self.dec) * 1000.0

    def start_mic_test(self) -> dict:
        """启动麦克风电平采集（设备沿用设置里的录音设备）。"""
        device = self.lib.settings.get("mic_device") or None
        return self.mic_meter.start(device)

    def stop_mic_test(self) -> dict:
        self.mic_meter.stop()
        return self.mic_meter.status()

    def mic_test_status(self) -> dict:
        return self.mic_meter.status()

    def level(self) -> float:
        """当前输出电平（取扬声器输出在 WASAPI 回调中测得的峰值）。"""
        out = self.outputs.get("speakers") or (next(iter(self.outputs.values()), None))
        return round(out.peak, 3) if out else 0.0

    def spectrum(self, buckets: int = 28) -> list[float]:
        """实时频谱：读取扬声器输出回调内生成的频谱快照（0~1）。

        关键：解码 mixer 正被输出回调实时喂给设备，绝不能再从它身上 GetData 取 FFT，
        否则那一帧样本被偷走、输出错位爆裂。快照由 WasapiOutput 在回调线程内算好。
        空闲或无输出时返回空列表，前端回退用电平律动。
        """
        if not self.dec or self.status != "playing":
            return []
        out = self.outputs.get("speakers") or next(iter(self.outputs.values()), None)
        return list(out.fft_bins) if out and out.fft_bins else []

    def state(self) -> dict:
        cur = self.current
        return {
            "status": self.status,
            "positionMs": round(self.position_ms()),
            "durationMs": round(self.duration_ms()) if self.dec else (cur or {}).get("durationMs") or 0,
            "mode": self.current_mode,
            "by": self.started_by,
            "sound": cur,
            "level": round(self.level(), 3),
            "spectrum": [],
            "speakerVolume": self.lib.settings.get("speaker_volume", 1.0),
            "micVolume": self.lib.settings.get("mic_volume", 1.0),
            "playMode": self.lib.settings.get("play_mode", "both"),
            "repeat": self.lib.settings.get("repeat", False),
            "continue": self.lib.settings.get("continue_playback", False),
            "hotkeysEnabled": self.lib.settings.get("hotkeys_enabled", True),
            "autokeysEnabled": (self.lib.settings.get("autokeys") or {}).get("enabled", False),
            "recording": self.recording,
            "micMuted": self.mic_muted,
            "overlayMode": (self.lib.settings.get("ui") or {}).get("overlay_mode", "playing"),
            "queue": [dict(self.lib.sound(i) or {"id": i, "title": "?"}) for i in self.queue],
            "workflow": self.workflow,
            "outputs": {k: {"device": v.device} for k, v in self.outputs.items()},
        }

    # ---------- 播放队列 ----------
    def queue_add(self, sid: str, next: bool = False, mode: Optional[str] = None) -> dict:
        s = self.lib.sound(sid)
        if not s:
            raise ValueError("声音不存在")
        if next:
            self.queue.insert(0, sid)
        else:
            if sid in self.queue:
                self.queue.remove(sid)
            self.queue.append(sid)
        self._queue_mode = mode or self._queue_mode
        self.emit("state", self.state())
        return self.queue_state()

    def queue_remove(self, sid: str) -> dict:
        self.queue = [x for x in self.queue if x != sid]
        self.emit("state", self.state())
        return self.queue_state()

    def queue_clear(self) -> dict:
        self.queue.clear()
        self.emit("state", self.state())
        return self.queue_state()

    def queue_state(self) -> dict:
        return {"items": [dict(self.lib.sound(i) or {"id": i, "title": "?"}) for i in self.queue]}

    # ---------- 任务流 ----------
    def workflow_run(self, wid: str) -> dict:
        wf = next((w for w in self.lib.workflows() if w["id"] == wid), None)
        if not wf:
            raise ValueError("任务流不存在")
        if not wf.get("steps"):
            raise ValueError("任务流没有步骤")
        self._wf_token += 1
        token = self._wf_token
        self.workflow = {"id": wid, "name": wf.get("name", ""), "step": 0, "total": len(wf["steps"])}
        threading.Thread(target=self._wf_loop, args=(wf, token), daemon=True, name="sd-workflow").start()
        self.emit("state", self.state())
        return dict(self.workflow)

    def workflow_stop(self) -> None:
        self._wf_token += 1
        if self.workflow:
            self.workflow = None
            self.emit("workflow", {"running": False})
            self.emit("state", self.state())

    def _wf_loop(self, wf: dict, token: int) -> None:
        steps = wf["steps"]
        rounds = int(wf.get("repeat") or 0) + 1  # repeat = 额外重复次数
        try:
            for _ in range(rounds):
                for i, st in enumerate(steps):
                    if token != self._wf_token:
                        return
                    self.workflow = {"id": wf["id"], "name": wf.get("name", ""), "step": i, "total": len(steps)}
                    self.emit("workflow", {"running": True, **self.workflow})
                    typ = st.get("type") or "sound"
                    if typ == "delay":
                        pass
                    elif typ == "stop_all":
                        self.queue.clear()
                        self.stop_internal(fade=False)  # 不结束任务流本身
                        self.emit("state", self.state())
                    elif typ == "mode":
                        self.lib.settings["play_mode"] = st.get("mode") or "both"
                        self.emit("state", self.state())
                    elif typ == "volume":
                        vol = max(0.0, min(1.0, float(st.get("volume", 1.0))))
                        if st.get("target") == "mic":
                            self.set_mic_volume(vol)
                        else:
                            self.set_speaker_volume(vol)
                    else:
                        if typ == "random":
                            self.play_random(st.get("categoryId") or None, st.get("mode") or None)
                        else:
                            s = self.lib.sound(st.get("soundId"))
                            if s:
                                self.play_sound(s, st.get("mode") or None, "workflow")
                        # 等待播完（最多 10 分钟）
                        t0 = time.time()
                        while time.time() - t0 < 600:
                            if token != self._wf_token:
                                return
                            if self.current is None or self.status == "stopped":
                                break
                            time.sleep(0.05)
                    delay = float(st.get("delayMs") or 0) / 1000.0
                    if delay > 0:
                        self.workflow["delayUntil"] = int(time.time() * 1000 + delay * 1000)
                        self.emit("workflow", {"running": True, **self.workflow})
                        t1 = time.time()
                        while time.time() - t1 < delay:
                            if token != self._wf_token:
                                return
                            time.sleep(0.05)
        finally:
            if token == self._wf_token:
                self.workflow = None
                self.emit("workflow", {"running": False})
                self.emit("state", self.state())

    # ---------- 悬停试听 ----------
    def preview(self, sound: dict, seconds: float = 3.0) -> None:
        """低音量预览前 N 秒：独立 BASS 输出，不经过主 mixer，不会进入麦克风。"""
        self._preview_stop.set()
        path = self._playable_path(sound)
        if not path or not Path(path).exists():
            return
        self._preview_stop = threading.Event()
        ev = self._preview_stop
        vol = float(self.lib.settings.get("preview_volume", 0.35))

        def run() -> None:
            try:
                self.bass.preview_play(path, seconds, vol, ev)
            except Exception:
                pass

        self._preview_thread = threading.Thread(target=run, daemon=True, name="sd-preview")
        self._preview_thread.start()

    def preview_stop(self) -> None:
        self._preview_stop.set()

    # ---------- 监控 ----------
    def _state_sig(self) -> str:
        """轻量状态指纹：仅用于判断空闲/暂停时状态是否真的变化，避免静态状态反复广播。"""
        st = self.state()
        sound = st.get("sound") or {}
        return json.dumps(
            [st.get("status"), st.get("mode"), st.get("by"), st.get("recording"),
             st.get("micMuted"), st.get("repeat"), st.get("playMode"), sound.get("id"),
             len(st.get("queue") or [])],
            ensure_ascii=False,
        )

    def _monitor_loop(self) -> None:
        last_emit = 0.0
        while True:
            time.sleep(0.04)
            try:
                with self.lock:
                    self._reap_fading()
                    # 读 self.dec 与判活必须在锁内：否则可能拿到一个刚被播放线程释放、句柄已被复用的解码器
                    dec = self.dec
                    active_end = bool(dec) and not self.paused and self.bass.mix.BASS_Mixer_ChannelIsActive(dec) == 0
                # 片段区间：播到结束秒即视为结束（与自然播完走同一套收尾/队列流程）
                seg_end = self._seg_end
                over = (
                    bool(dec)
                    and not self.paused
                    and seg_end is not None
                    and self.position_ms() / 1000.0 >= seg_end
                )
                ended = active_end or over
                if ended:
                    self._on_ended()
                now = time.time()
                sig = self._state_sig()
                live = self.status == "playing" or self.recording
                if live:
                    # 播放/录音：进度与电平在变化，按 100ms 节奏实时推送
                    if now - last_emit > 0.1:
                        last_emit = now
                        self._last_state_sig = sig
                        st = self.state()
                        st["spectrum"] = self.spectrum()
                        self.emit("state", st)
                elif sig != self._last_state_sig:
                    # 暂停/空闲：状态是静态的，仅在指纹变化（暂停、切模式、改音量、队列变动等）时推一次
                    self._last_state_sig = sig
                    self.emit("state", self.state())
            except Exception:
                pass

    def _on_ended(self) -> None:
        cur = self.current
        by = self.started_by
        self.stop_internal(fade=False)
        self.emit("sound_ended", {"sound": cur})
        # 1) 播放队列优先
        if self.queue:
            sid = self.queue.pop(0)
            nxt = self.lib.sound(sid)
            if nxt:
                self.play_sound(nxt, self._queue_mode, self._queue_by)
                return
        if by == "hotkey" and self.lib.settings.get("auto_stop_on_hotkey", True):
            self.emit("state", self.state())
            return
        if by == "workflow":
            return  # 任务流自行控制节奏
        s = self.lib.settings
        if s.get("repeat") and cur:
            self.play_sound(cur, self.current_mode, by)
            return
        if s.get("continue_playback") and cur:
            nxt = self._neighbor(cur, 1)
            if nxt:
                self.play_sound(nxt, self.current_mode, by)
                return
        self.emit("state", self.state())

    def _neighbor(self, sound: dict, step: int) -> Optional[dict]:
        siblings = [s for s in self.lib.data["sounds"] if s.get("categoryId") == sound.get("categoryId") and not s.get("hidden")]
        try:
            i = next(i for i, s in enumerate(siblings) if s["id"] == sound["id"])
        except StopIteration:
            return None
        j = i + step
        return siblings[j] if 0 <= j < len(siblings) else None

    def next_sound(self) -> None:
        if self.queue:
            s = self.lib.sound(self.queue.pop(0))
            if s:
                self.play_sound(s, self._queue_mode, "ui")
                return
        if self.current:
            nxt = self._neighbor(self.current, 1)
            if nxt:
                self.play_sound(nxt, self.current_mode, "ui")
                return
        self.play_index(1)

    def prev_sound(self) -> None:
        if self.current and self.position_ms() > 3000:
            self.seek(0)
            return
        if self.current:
            prv = self._neighbor(self.current, -1)
            if prv:
                self.play_sound(prv, self.current_mode, "ui")
                return
        self.play_index(-1)

    def play_index(self, index: int, mode: Optional[str] = None) -> None:
        """全局索引播放（1 起）；负数表示倒数。"""
        sounds = self.lib.all_sounds()
        if not sounds:
            return
        if index > 0:
            s = sounds[index - 1] if index <= len(sounds) else None
        else:
            s = sounds[index]
        if s:
            self.play_sound(s, mode or self.lib.settings.get("play_mode"), "hotkey")

    def play_random(self, category_id: Optional[str] = None, mode: Optional[str] = None) -> None:
        import random

        pool = self.lib.sounds_in_category(category_id) if category_id else self.lib.all_sounds()
        pool = [s for s in pool if not s.get("missing")]
        if pool:
            self.play_sound(random.choice(pool), mode or self.lib.settings.get("play_mode"), "ui")

    def play_again(self) -> None:
        if self.current:
            self.play_sound(self.current, self.current_mode, "ui")
        elif self.lib.recent(1):
            self.play_sound(self.lib.recent(1)[0])

    # ---------- 录音 ----------
    def start_recording(self, source: str = "speakers") -> dict:
        with self.lock:
            if self._recorder:
                return self.recording or {}
            self.refresh_devices()
            dev = None
            if source == "speakers":
                spk, _ = self._pick_devices()
                if spk:
                    dev = self.bass.loopback_of(self.devices, spk)
            else:
                inputs = [d for d in self.devices if d["is_input"] and d["enabled"]]
                want = (self.lib.settings.get("recorder", {}).get("mic_device") or "").lower()
                dev = next((d for d in inputs if d["id"].lower() == want), None) or (inputs[0] if inputs else None)
            if not dev:
                raise RuntimeError("没有找到可用的录音设备")
            rec = LoopbackRecorder(self.bass, dev["index"])
            rec.start()
            self._recorder = rec
            self.recording = {"source": source, "startedAt": time.time(), "device": dev["name"], "peak": 0.0}
            if source == "speakers" and self.lib.settings.get("recorder", {}).get("mute_mic_while_recording", True):
                self.set_mic_muted(True)  # 只录系统声音：临时屏蔽麦克风输出，避免录到自己的声音
            self.emit("recording", self.recording)
            return self.recording

    def recording_state(self) -> Optional[dict]:
        if self.recording and self._recorder:
            self.recording["elapsed"] = round(time.time() - self.recording["startedAt"], 1)
            self.recording["peak"] = round(self._recorder.peak, 3)
            max_s = int(self.lib.settings.get("recorder", {}).get("max_seconds") or 0)
            if max_s and self.recording["elapsed"] >= max_s:
                return self.stop_recording()
        return self.recording

    def stop_recording(self, discard: bool = False) -> Optional[dict]:
        with self.lock:
            rec = self._recorder
            self._recorder = None
        if not rec:
            return None
        pcm, sr, ch = rec.stop()
        if self._mic_muted_for_rec:
            self.set_mic_muted(False)
        self.recording = None
        self.emit("recording", None)
        if discard or len(pcm) < 8:
            return None
        return self._finish_recording(pcm, sr, ch, rec.info.get("name", ""))

    def _finish_recording(self, pcm, sr: int, ch: int, device: str) -> dict:
        import numpy as np

        cfg = self.lib.settings.get("recorder", {})
        arr = np.frombuffer(pcm, dtype=np.float32)
        if cfg.get("trim_silence", True):
            thr = 0.01
            env = np.abs(arr).reshape(-1, max(1, ch))
            idx = np.where(env.max(axis=1) > thr)[0]
            if idx.size:
                a = max(0, idx[0] - int(0.05 * sr))
                b = min(len(env), idx[-1] + int(0.1 * sr))
                arr = arr[a * ch : b * ch]
        if cfg.get("normalize", True):
            lufs = measure_lufs(arr, sr, ch)
            g = gain_for(lufs, -23.0)
            pk = peak_dbfs(arr)
            if np.isfinite(pk) and pk + 20 * np.log10(g) > -1.0:
                g = 10 ** ((-1.0 - pk) / 20.0)
            arr = arr * g
        out_dir = Path(cfg.get("dir") or (self.lib.data_dir / "recordings"))
        out_dir.mkdir(parents=True, exist_ok=True)
        base = time.strftime("录音 %Y-%m-%d %H%M%S")
        wav = out_dir / f"{base}.wav"
        media.save_wav(str(wav), arr, sr, ch)
        fmt = (cfg.get("format") or "m4a").lower()
        final = wav
        if fmt in ("mp3", "m4a"):
            try:
                final = out_dir / f"{base}.{fmt}"
                media.encode_pcm(str(wav), fmt, str(final))
                wav.unlink(missing_ok=True)
            except Exception:
                final = wav
        cat = "default"
        entry = self.lib.add_sound(str(final), cat, title=final.stem, duration_ms=len(arr) / ch / sr * 1000, source="record", position=cfg.get("insert", "end"))
        self.emit("sound_added", {"sound": entry})
        return entry

    def measure_voice(self, seconds: float = 5.0) -> dict:
        self.refresh_devices()
        inputs = [d for d in self.devices if d["is_input"] and d["enabled"]]
        if not inputs:
            raise RuntimeError("没有麦克风")
        want = (self.lib.settings.get("recorder", {}).get("mic_device") or "").lower()
        dev = next((d for d in inputs if d["id"].lower() == want), inputs[0])
        rec = LoopbackRecorder(self.bass, dev["index"])
        rec.start()
        self.emit("voice_measuring", {"seconds": seconds, "device": dev["name"]})
        time.sleep(seconds)
        pcm, sr, ch = rec.stop()
        lufs = measure_lufs(pcm, sr, ch)
        if lufs == float("-inf"):
            raise RuntimeError("没有检测到声音，请大声说话")
        self.lib.settings.setdefault("normalization", {})["voice_lufs"] = round(lufs, 1)
        return {"lufs": round(lufs, 1), "device": dev["name"]}

    # ---------- TTS ----------
    def tts_voices(self) -> list[dict]:
        from .tts import list_voices

        return list_voices()

    def tts_generate(self, text: str, add_to_library: bool = True, voice: Optional[str] = None, rate: Optional[int] = None, pitch: Optional[int] = None, volume: Optional[int] = None) -> dict:
        from .tts import synth

        cfg = dict(self.lib.settings.get("tts", {}))
        if voice:
            cfg["voice"] = voice
        if rate is not None:
            cfg["rate"] = rate
        if pitch is not None:
            cfg["pitch"] = pitch
        if volume is not None:
            cfg["volume"] = volume
        out_dir = Path(self.lib.settings.get("recorder", {}).get("dir") or (self.lib.data_dir / "recordings"))
        out_dir.mkdir(parents=True, exist_ok=True)
        raw = out_dir / f"tts-{int(time.time())}.wav"
        synth(text, str(raw), cfg.get("voice", ""), int(cfg.get("rate", 0)), int(cfg.get("pitch", 0)), int(cfg.get("volume", 100)))
        # 统一转成 48k 立体声，并用响度归一
        pcm, sr, ch = self.bass.decode_all(str(raw))
        import numpy as np

        arr = np.frombuffer(pcm, dtype=np.float32)
        lufs = measure_lufs(arr, sr, ch)
        arr = arr * gain_for(lufs, -23.0)
        final = raw
        media.save_wav(str(raw), arr, sr, ch)
        info = self.bass.probe(str(raw)) or {}
        entry = None
        if add_to_library:
            entry = self.lib.add_sound(str(final), None, title=text[:24], duration_ms=info.get("duration", 0) * 1000, source="tts", position=self.lib.settings.get("recorder", {}).get("insert", "end"))
            self.emit("sound_added", {"sound": entry})
        return {"path": str(final), "sound": entry, "durationMs": info.get("duration", 0) * 1000}

    # ---------- 编辑器 ----------
    def _ffmpeg_filter(self, arr, sr: int, ch: int, flt: str) -> tuple:
        """经 ffmpeg 滤镜处理（变速保音高 / 变调保时长），返回 (新数组, 采样率)。"""
        import tempfile
        import uuid

        tmp = Path(tempfile.gettempdir()) / f"sd-filter-{uuid.uuid4().hex[:8]}.wav"
        media.save_wav(str(tmp), arr, sr, ch)
        try:
            media.run_filter(str(tmp), flt)
            pcm, sr2, ch2 = self.bass.decode_all(str(tmp))
            import numpy as np

            out = np.frombuffer(pcm, dtype=np.float32).copy()
            if ch2 != ch:
                out = _to_channels(out, ch2, ch)
            return out, sr2
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass

    def edit(self, path: str, op: str, args: dict, out_path: Optional[str] = None) -> dict:
        import numpy as np

        pcm, sr, ch = self.bass.decode_all(path)
        arr = np.frombuffer(pcm, dtype=np.float32).copy()
        if op == "trim":
            a = int(float(args.get("start", 0)) * sr) * ch
            b = int(float(args.get("end", len(arr) / ch / sr)) * sr) * ch
            arr = arr[a:b]
        elif op == "cut":
            a = int(float(args.get("start", 0)) * sr) * ch
            b = int(float(args.get("end", 0)) * sr) * ch
            arr = np.concatenate([arr[:a], arr[b:]])
        elif op == "fade_in":
            n = min(len(arr), int(float(args.get("ms", 500)) / 1000 * sr) * ch)
            ramp = np.linspace(0, 1, n, dtype=np.float32)
            arr[:n] *= ramp
        elif op == "fade_out":
            n = min(len(arr), int(float(args.get("ms", 500)) / 1000 * sr) * ch)
            ramp = np.linspace(1, 0, n, dtype=np.float32)
            arr[-n:] *= ramp
        elif op == "normalize":
            target = float(args.get("lufs", -23.0))
            lufs = measure_lufs(arr, sr, ch)
            g = gain_for(lufs, target)
            pk = peak_dbfs(arr)
            if np.isfinite(pk) and pk + 20 * np.log10(g) > -1.0:
                g = 10 ** ((-1.0 - pk) / 20.0)
            arr = arr * g
        elif op == "gain":
            arr = arr * 10 ** (float(args.get("db", 0)) / 20.0)
        elif op == "reverse":
            arr = arr[::-1].copy()
        elif op == "speed":
            arr, sr = self._ffmpeg_filter(arr, sr, ch, f"atempo={max(0.5, min(2.0, float(args.get('rate', 1.0)))):.4f}")
        elif op == "pitch":
            semi = max(-12.0, min(12.0, float(args.get("semitones", 0))))
            ratio = 2 ** (semi / 12)
            arr, sr = self._ffmpeg_filter(arr, sr, ch, f"asetrate={int(sr * ratio)},aresample={sr},atempo={1 / ratio:.6f}")
        elif op == "remove_silence":
            arr = _remove_silence(arr, sr, ch, float(args.get("threshold_db", -40)), float(args.get("min_ms", 300)), float(args.get("pad_ms", 60)), edges_only=False)
        elif op == "trim_silence":
            arr = _remove_silence(arr, sr, ch, float(args.get("threshold_db", -45)), 0, float(args.get("pad_ms", 30)), edges_only=True)
        elif op == "overlay":
            other = self.bass.decode_all(str(args.get("path") or ""))
            oarr = np.frombuffer(other[0], dtype=np.float32).copy()
            oarr = _resample_to(oarr, other[1], sr, ch) if other[1] != sr else oarr
            oarr = _to_channels(oarr, other[2], ch)
            oarr = oarr * 10 ** (float(args.get("gain_db", 0)) / 20.0)
            start = max(0, int(float(args.get("offset", 0)) * sr)) * ch
            need = start + len(oarr)
            if need > len(arr):
                arr = np.concatenate([arr, np.zeros(need - len(arr), dtype=np.float32)])
            arr[start:need] += oarr
            arr = np.clip(arr, -1.0, 1.0)
        else:
            raise ValueError(f"未知操作: {op}")
        out = out_path or path
        fmt = Path(out).suffix.lower()
        if fmt == ".wav":
            media.save_wav(out, arr, sr, ch)
        else:
            tmp = str(Path(out).with_suffix(".sd-tmp.wav"))
            media.save_wav(tmp, arr, sr, ch)
            media.encode_pcm(tmp, fmt.lstrip("."), out)
            os.unlink(tmp)
        return {"path": out, "durationMs": len(arr) / ch / sr * 1000}

    def waveform(self, path: str, points: int = 600, use_cache: bool = True) -> list[float]:
        import numpy as np

        key = (path, points)
        if use_cache:
            try:
                mtime = int(os.path.getmtime(path))
                hit = self._wf_cache.get(key)
                if hit and hit[0] == mtime:
                    return hit[1]
            except OSError:
                pass
        with self._wf_sem:
            try:
                pcm, sr, ch = self.bass.decode_all(path)
            except Exception:
                return []
        arr = np.frombuffer(pcm, dtype=np.float32)
        if arr.size == 0:
            return []
        mono = np.abs(arr).reshape(-1, ch).max(axis=1)
        n = min(points, len(mono))
        idx = np.linspace(0, len(mono), n + 1).astype(int)
        peaks = [float(mono[a:b].max()) if b > a else 0.0 for a, b in zip(idx[:-1], idx[1:])]
        m = max(peaks) or 1.0
        out = [round(p / m, 3) for p in peaks]
        if use_cache:
            try:
                self._wf_cache[key] = (int(os.path.getmtime(path)), out)
                if len(self._wf_cache) > 2000:
                    self._wf_cache.pop(next(iter(self._wf_cache)))
                self._wf_dirty += 1
                self._save_wf_cache()
            except OSError:
                pass
        return out

    def slice_to_sound(self, path: str, start_s: float, end_s: float, title: Optional[str] = None, fmt: str = "wav", category_id: Optional[str] = None) -> dict:
        """一键切片：从长音频/视频中截取 [start, end] 秒另存为新声音并加入库。"""
        import numpy as np

        if end_s <= start_s:
            raise ValueError("结束时间必须大于开始时间")
        pcm, sr, ch = self.bass.decode_all(path)
        a = int(max(0.0, start_s) * sr) * ch
        b = int(end_s * sr) * ch
        arr = np.frombuffer(pcm, dtype=np.float32)[a:b].copy()
        if arr.size == 0:
            raise ValueError("选区内没有音频")
        base = title or (Path(path).stem + f"-切片{start_s:.1f}s")
        out_dir = Path(self.lib.settings.get("recorder", {}).get("dir") or (self.lib.data_dir / "recordings"))
        out_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r'[\\/:*?"<>|]+', "_", base).strip() or "切片"
        ext = fmt if fmt in ("wav", "mp3", "m4a", "ogg", "flac") else "wav"
        out = out_dir / f"{safe}.{ext}"
        i = 2
        while out.exists():
            out = out_dir / f"{safe}-{i}.{ext}"
            i += 1
        if ext == "wav":
            media.save_wav(str(out), arr, sr, ch)
        else:
            tmp = str(out.with_suffix(".sd-tmp.wav"))
            media.save_wav(tmp, arr, sr, ch)
            media.encode_pcm(tmp, ext, str(out))
            os.unlink(tmp)
        dur = len(arr) / ch / sr * 1000
        sound = self.lib.add_sound(str(out), category_id or self.lib.data.get("selected_category"), title=safe, duration_ms=dur, source="slice")
        self.lib.save()
        return {"path": str(out), "sound": sound, "durationMs": dur}

    def shutdown(self) -> None:
        try:
            self.stop_recording(discard=True)
        except Exception:
            pass
        for o in self.outputs.values():
            try:
                o.stop()
                o.free()
            except Exception:
                pass
        self.outputs.clear()
        self._save_wf_cache(force=True)
