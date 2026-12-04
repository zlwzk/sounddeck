"""P1 断点修复与工程收口回归（pytest 版）：

1. 录音 / TTS 入库位置（末尾 / 开头）真正生效；
2. 语音触发（by=voice）纳入 AutoKeys PTT 与提示音评估来源；
3. 桌面订阅 category_selected、遥控页订阅 workflow/recording；
4. 工程缺口：requirements / spec 依赖登记、README 文案、TTS 残留自赋值清理。
"""
from __future__ import annotations

import tempfile
import types
from pathlib import Path

from sounddeck.engine import Engine
from sounddeck.library import Library

ROOT = Path(__file__).resolve().parents[1]


def test_insert_position_end_or_begin(tmp_path):
    lib = Library(tmp_path)
    lib.add_sound("a.wav", title="A")
    lib.add_sound("b.wav", title="B")
    assert [s["title"] for s in lib.data["sounds"]] == ["A", "B"]

    lib.add_sound("c.wav", title="C", position="begin")
    assert [s["title"] for s in lib.data["sounds"]] == ["C", "A", "B"]

    lib.add_sound("d.wav", title="D", position="end")
    assert lib.data["sounds"][-1]["title"] == "D"


class FakeAK:
    def __init__(self) -> None:
        self.calls: list[bool] = []

    def _rules(self) -> list[dict]:
        return [{"only_hotkey": True}]

    def _rule_applies(self, r: dict, by_hotkey: bool) -> bool:
        self.calls.append(by_hotkey)
        return by_hotkey


def _make_engine() -> tuple[Engine, FakeAK, list[int]]:
    e = object.__new__(Engine)
    ak = FakeAK()
    e.autokeys = ak
    e.lib = types.SimpleNamespace(
        settings={"voice_activation_sound": {"enabled": True, "path": str(ROOT / "README.md")}}
    )
    cues: list[int] = []
    e.play_voice_activation = lambda: cues.append(1)  # type: ignore[method-assign]
    return e, ak, cues


def test_voice_is_hotkey_source_for_cue():
    e, ak, cues = _make_engine()
    e._maybe_voice_cue("voice")
    assert ak.calls[-1] is True
    assert cues == [1]

    e._maybe_voice_cue("command")
    assert ak.calls[-1] is False
    assert len(cues) == 1


def test_source_guards():
    engine_src = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
    assert engine_src.count('by in ("hotkey", "remote", "voice")') == 2
    assert 'cfg.get("insert", "end")' in engine_src
    assert 'recorder", {}).get("insert", "end")' in engine_src

    tts_src = (ROOT / "sounddeck" / "tts.py").read_text(encoding="utf-8")
    assert "voice.Speak = voice.Speak" not in tts_src

    req_src = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    for dep in ("psutil", "send2trash", "vosk", "sounddevice"):
        assert dep in req_src, dep

    spec_src = (ROOT / "sounddeck.spec").read_text(encoding="utf-8")
    assert '"psutil"' in spec_src

    core_src = (ROOT / "sounddeck" / "web" / "app-core.js").read_text(encoding="utf-8")
    assert '"category_selected"' in core_src

    remote_src = (ROOT / "sounddeck" / "web" / "remote.html").read_text(encoding="utf-8")
    assert '"workflow"' in remote_src
    assert '"recording"' in remote_src

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "预留字段" not in readme
    assert "未开启识别引擎" not in readme
