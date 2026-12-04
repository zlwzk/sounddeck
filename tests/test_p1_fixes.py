"""P1 断点修复与工程收口回归：

1. 录音 / TTS 入库位置（末尾 / 开头）真正生效；
2. 语音触发（by=voice）纳入 AutoKeys PTT 与提示音评估来源；
3. 桌面订阅 category_selected、遥控页订阅 workflow/recording；
4. 工程缺口：requirements / spec 依赖登记、README 文案、TTS 残留自赋值清理。
"""
from __future__ import annotations

import sys
import tempfile
import types
from pathlib import Path

ROOT = Path(r"E:\DoubaoProjects\sounddeck")
sys.path.insert(0, str(ROOT))

from sounddeck.library import Library  # noqa: E402

fails = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "")
    if not cond:
        fails.append(name)


# ---------- 1. 入库位置 ----------
tmp = Path(tempfile.mkdtemp(prefix="sd_p1_"))
lib = Library(tmp)

lib.add_sound("a.wav", title="A")
lib.add_sound("b.wav", title="B")
check("默认末尾追加", [s["title"] for s in lib.data["sounds"]] == ["A", "B"])

lib.add_sound("c.wav", title="C", position="begin")
check("position=begin 插到开头", [s["title"] for s in lib.data["sounds"]] == ["C", "A", "B"])

lib.add_sound("d.wav", title="D", position="end")
check("position=end 仍落末尾", [s["title"] for s in lib.data["sounds"]][-1] == "D")

# ---------- 2. 语音触发纳入 AutoKeys / 提示音来源 ----------
from sounddeck.engine import Engine  # noqa: E402


class FakeAK:
    def __init__(self) -> None:
        self.calls: list[bool] = []

    def _rules(self) -> list[dict]:
        return [{"only_hotkey": True}]

    def _rule_applies(self, r: dict, by_hotkey: bool) -> bool:
        self.calls.append(by_hotkey)
        return by_hotkey


e = object.__new__(Engine)
ak = FakeAK()
e.autokeys = ak
e.lib = types.SimpleNamespace(
    settings={"voice_activation_sound": {"enabled": True, "path": str(ROOT / "README.md")}}
)
cues: list[int] = []
e.play_voice_activation = lambda: cues.append(1)  # type: ignore[method-assign]

e._maybe_voice_cue("voice")
check("voice 被视为热键来源并触发提示音", ak.calls[-1] is True and cues == [1])

e._maybe_voice_cue("command")
check("非热键来源（command）不触发提示音", ak.calls[-1] is False and len(cues) == 1)

# ---------- 3. 事件订阅 / 工程收口（源码守卫） ----------
engine_src = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
check("engine 两处 eligibility 均包含 voice", engine_src.count('by in ("hotkey", "remote", "voice")') == 2)
check("录音入库读取 insert 配置", 'cfg.get("insert", "end")' in engine_src)
check("TTS 入库读取 recorder.insert", 'recorder", {}).get("insert", "end")' in engine_src)

tts_src = (ROOT / "sounddeck" / "tts.py").read_text(encoding="utf-8")
check("TTS 残留空自赋值已清理", "voice.Speak = voice.Speak" not in tts_src)

req_src = (ROOT / "requirements.txt").read_text(encoding="utf-8")
for dep in ("psutil", "send2trash", "vosk", "sounddevice"):
    check(f"requirements 已登记 {dep}", dep in req_src)

spec_src = (ROOT / "sounddeck.spec").read_text(encoding="utf-8")
check("spec hiddenimports 含 psutil", '"psutil"' in spec_src)

core_src = (ROOT / "sounddeck" / "web" / "app-core.js").read_text(encoding="utf-8")
check("桌面订阅 category_selected", '"category_selected"' in core_src)

remote_src = (ROOT / "sounddeck" / "web" / "remote.html").read_text(encoding="utf-8")
check("遥控页订阅 workflow 事件", '"workflow"' in remote_src)
check("遥控页订阅 recording 事件", '"recording"' in remote_src)

readme = (ROOT / "README.md").read_text(encoding="utf-8")
check("README 不再把语音触发写成预留", "预留字段" not in readme and "未开启识别引擎" not in readme)

print("\nRESULT ok=%d fail=%d" % (len(fails) == 0 and 1 or 0, len(fails)))
sys.exit(1 if fails else 0)
