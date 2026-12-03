"""语音触发离线测试：用 Windows SAPI 合成「鼓掌」语音 → Vosk 识别 → 触发词匹配逻辑。
用法：python tests/smoke_voice.py"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("APPDATA", str(Path(tempfile.gettempdir()) / "sd_qa"))
from sounddeck import voice  # noqa: E402

tmp = Path(tempfile.mkdtemp(prefix="sd_voice_"))
wav = tmp / "speech.wav"
ps = f"Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile('{wav}'); $s.Speak('鼓掌'); $s.Dispose()"
subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, capture_output=True)
# 转成 16k 单声道 16bit
import numpy as np  # noqa: E402

with wave.open(str(wav)) as w:
    sr, ch, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
    raw = w.readframes(n)
data = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
if ch > 1:
    data = data.reshape(-1, ch).mean(axis=1)
if sr != 16000:
    idx = np.linspace(0, len(data) - 1, int(len(data) * 16000 / sr))
    data = np.interp(idx, np.arange(len(data)), data)
pcm = data.astype(np.int16).tobytes()

from vosk import KaldiRecognizer, Model, SetLogLevel  # noqa: E402

SetLogLevel(-1)
mdir = voice.find_model()
assert mdir, "模型未找到"
rec = KaldiRecognizer(Model(str(mdir)), 16000)
rec.AcceptWaveform(pcm)
text = json.loads(rec.FinalResult()).get("text", "")
print("识别结果:", text)


class FakeApp:
    class lib:
        settings = {}
        data = {"sounds": [{"id": "a", "title": "鼓掌音效", "voiceTrigger": "鼓掌, 掌声", "path": "x"}]}

        @staticmethod
        def sound(sid):
            return next((s for s in FakeApp.lib.data["sounds"] if s["id"] == sid), None)

    class engine:
        played = []

        @classmethod
        def emit(cls, *a):
            pass

        @classmethod
        def play_sound(cls, s, mode, by):
            cls.played.append((s["id"], by))


vt = voice.VoiceTrigger(FakeApp())
vt._on_text(text)
print("命中:", vt.last_hit, "播放:", FakeApp.engine.played)
assert FakeApp.engine.played and FakeApp.engine.played[0] == ("a", "voice"), "未触发"
vt._on_text("今天天气不错")
assert not vt.last_hit, "无关语句不应触发"
print("PASS 语音触发匹配")
