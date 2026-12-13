"""语音按键（VoiceKeys）M1 自动化断言：

- 进程名 / 文本归一化；规则与 Profile 清洗、动作校验；
- 配置存储：读写、删除、快照、损坏自愈；
- 引擎匹配：关闭不触发、命中注入、冷却、默认 Profile；
- 进程监控匹配：黑/白名单、进程绑定、默认兜底；
- 注入替身记录键盘 / 鼠标动作。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sounddeck.voice_keys_model import (
    clean_profile,
    clean_rule,
    norm_text,
    normalize_process,
    validate_action,
    rule_valid,
)
from sounddeck.voice_keys_store import VoiceKeysStore
from sounddeck.voice_keys_action import ActionInjector
from sounddeck.voice_keys import VoiceKeys


# ---------- 归一化 ----------

def test_normalize_process():
    assert normalize_process("Game.exe") == "game"
    assert normalize_process("  GAME.EXE ") == "game"
    # 不能用 rstrip(".exe")：结尾 e 不能被啃掉
    assert normalize_process("gvkprobe.exe") == "gvkprobe"
    assert normalize_process("") == ""


def test_norm_text():
    assert norm_text(" 开 火 ！") == "开火"
    assert norm_text("Jump, UP") == "jumpup"


# ---------- 规则 / 动作清洗校验 ----------

def test_clean_rule_phrases_split():
    r = clean_rule({"phrases": "开火, 跳跃", "action": {"type": "key", "keys": ["space"]}})
    assert r["phrases"] == ["开火", "跳跃"]
    assert r["enabled"] is True
    assert r["action"]["type"] == "key"
    assert r["id"]


def test_validate_action_key():
    ok, _ = validate_action({"type": "key", "keys": ["ctrl", "shift", "a"]})
    assert ok
    ok, reason = validate_action({"type": "key", "keys": []})
    assert not ok and reason


def test_validate_action_mouse_wheel():
    assert validate_action({"type": "mouse", "button": "left"})[0]
    assert not validate_action({"type": "mouse", "button": "nope"})[0]
    assert validate_action({"type": "wheel", "wheel": "up"})[0]
    assert not validate_action({"type": "wheel", "wheel": "side"})[0]


def test_validate_action_macro():
    assert not validate_action({"type": "macro", "macro": []})[0]
    ok, _ = validate_action({"type": "macro", "macro": [{"keys": ["b"]}]})
    assert ok


def test_rule_valid_requires_phrases_and_enabled():
    r = clean_rule({"phrases": ["开火"], "action": {"type": "mouse", "button": "right"}})
    assert rule_valid(r)
    r["enabled"] = False
    assert not rule_valid(r)


def test_clean_profile_normalizes_processes():
    p = clean_profile({"name": "FPS", "processes": ["Game.exe", "other.EXE"], "rules": []})
    assert p["processes"] == ["game", "other"]
    assert p["id"]


# ---------- 存储 ----------

def test_store_settings_roundtrip(tmp_path):
    store = VoiceKeysStore(tmp_path)
    store.save_settings({"enabled": True, "cooldown": 3.0, "blacklist": ["explorer.EXE"]})
    s = store.load_settings()
    assert s["enabled"] is True
    assert s["cooldown"] == 3.0
    assert s["blacklist"] == ["explorer"]


def test_store_profile_crud(tmp_path):
    store = VoiceKeysStore(tmp_path)
    p = store.save_profile({"name": "FPS", "processes": ["game.exe"], "rules": [{"phrases": ["开火"], "action": {"type": "mouse", "button": "left"}}]})
    got = store.get_profile(p["id"])
    assert got and got["name"] == "FPS"
    assert len(store.list_profiles()) == 1
    assert store.delete_profile(p["id"])
    assert store.get_profile(p["id"]) is None


def test_store_snapshot_and_list(tmp_path):
    store = VoiceKeysStore(tmp_path)
    store.save_profile({"name": "P1", "rules": []})
    dest = store.snapshot("test")
    assert dest.exists()
    assert "test" in " ".join(store.list_snapshots())


def test_store_corrupt_recovers_from_bak(tmp_path):
    store = VoiceKeysStore(tmp_path)
    store.save_settings({"enabled": True, "cooldown": 2.0})
    # 主文件写坏，.bak 仍是好的；清掉内存缓存模拟重启后重读
    store.settings_path().write_text("{ broken json", encoding="utf-8")
    store._settings = None
    s = store.load_settings()
    assert s["enabled"] is True  # 从 .bak 恢复
    corrupt = list(store.root.glob("*.corrupt-*"))
    assert corrupt


# ---------- 引擎 ----------

class _FakeLib:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir


class _FakeApp:
    def __init__(self, data_dir: Path):
        self.lib = _FakeLib(data_dir)
        self.events = []

    def _broadcast(self, event: str, data: dict) -> None:
        self.events.append((event, data))


class _Simulator:
    def __init__(self):
        self.calls = []

    def record(self, kind: str, payload: dict) -> None:
        self.calls.append((kind, payload))


def _make_engine(tmp_path: Path, sim: _Simulator) -> VoiceKeys:
    app = _FakeApp(tmp_path)
    vk = VoiceKeys(app)
    vk.injector = ActionInjector(sim)
    return vk


def test_engine_disabled_does_not_fire(tmp_path):
    sim = _Simulator()
    vk = _make_engine(tmp_path, sim)
    vk.on_text("开火")
    assert sim.calls == []


def test_engine_hit_injects_and_cooldown(tmp_path):
    sim = _Simulator()
    vk = _make_engine(tmp_path, sim)
    profile = vk.save_profile({
        "name": "FPS",
        "processes": ["game.exe"],
        "rules": [{"phrases": ["开火"], "action": {"type": "mouse", "button": "left"}}],
    })
    vk.watcher._matched = profile  # 模拟进程已匹配（不启动监控线程）
    vk.store.save_settings({"enabled": True, "cooldown": 2.0})

    vk.on_text("快开火")
    assert len(sim.calls) == 1
    assert sim.calls[0][0] == "mouse"
    assert vk.last_hit["ok"] is True

    # 冷却内再触发不应重复注入
    vk.on_text("开火")
    assert len(sim.calls) == 1


def test_engine_no_profile_no_fire(tmp_path):
    sim = _Simulator()
    vk = _make_engine(tmp_path, sim)
    vk.store.save_settings({"enabled": True})
    vk.on_text("开火")
    assert sim.calls == []


def test_engine_default_profile_fallback(tmp_path):
    sim = _Simulator()
    vk = _make_engine(tmp_path, sim)
    profile = vk.save_profile({"name": "默认", "rules": [{"phrases": ["跳跃"], "action": {"type": "key", "keys": ["space"]}}]})
    vk.store.save_settings({"enabled": True, "defaultProfile": profile["id"]})
    vk.on_text("跳跃")
    assert sim.calls and sim.calls[0][0] == "key"


# ---------- 进程监控匹配 ----------

def test_watcher_match_blacklist_whitelist(tmp_path):
    store = VoiceKeysStore(tmp_path)
    profile = store.save_profile({"name": "FPS", "processes": ["game.exe"], "rules": []})
    watcher = _watcher(store, {"blacklist": ["cheat.exe"], "whitelist": []})
    assert watcher.match("game.exe")["id"] == profile["id"]
    assert watcher.match("cheat.exe") is None

    watcher_wl = _watcher(store, {"blacklist": [], "whitelist": ["other.exe"]})
    assert watcher_wl.match("game.exe") is None


def test_watcher_match_default_fallback(tmp_path):
    store = VoiceKeysStore(tmp_path)
    profile = store.save_profile({"name": "默认", "processes": [], "rules": []})
    watcher = _watcher(store, {"defaultProfile": profile["id"]})
    matched = watcher.match("random.exe")
    assert matched and matched["id"] == profile["id"]


def _watcher(store: VoiceKeysStore, settings: dict):
    from sounddeck.voice_keys_watch import ProcessWatcher

    return ProcessWatcher(
        profiles_getter=store.list_profiles,
        settings_getter=lambda: settings,
        on_match=lambda *_: None,
    )


# ---------- 注入替身 ----------

def test_injector_key_and_mouse_record():
    sim = _Simulator()
    inj = ActionInjector(sim)
    inj.run({"type": "key", "keys": ["ctrl", "a"]})
    inj.run({"type": "mouse", "button": "right"})
    assert sim.calls == [("key", {"keys": ["ctrl", "a"]}), ("mouse", {"button": "right"})]


def test_injector_hold_record():
    sim = _Simulator()
    inj = ActionInjector(sim)
    res = inj.run({"type": "hold", "keys": ["shift"], "holdMs": 350})
    assert res["ok"] is True
    assert sim.calls == [("hold", {"keys": ["shift"], "holdMs": 350})]


def test_injector_repeat_record():
    sim = _Simulator()
    inj = ActionInjector(sim)
    res = inj.run({"type": "repeat", "keys": ["space"], "repeat": {"times": 3, "intervalMs": 120}})
    assert res["ok"] is True
    assert sim.calls == [("repeat", {"keys": ["space"], "times": 3, "intervalMs": 120})]


def test_injector_wheel_record():
    sim = _Simulator()
    inj = ActionInjector(sim)
    inj.run({"type": "wheel", "wheel": "up"})
    inj.run({"type": "wheel", "wheel": "down"})
    inj.run({"type": "wheel", "wheel": "left"})
    assert sim.calls[0] == ("wheel", {"wheel": "up", "delta": 1})
    assert sim.calls[1] == ("wheel", {"wheel": "down", "delta": -1})
    assert sim.calls[2] == ("wheel", {"wheel": "left", "supported": False})


def test_injector_macro_record():
    sim = _Simulator()
    inj = ActionInjector(sim)
    steps = [{"keys": ["b"], "holdMs": 80, "gapMs": 60}, {"keys": ["1"]}]
    res = inj.run({"type": "macro", "macro": steps})
    assert res["ok"] is True
    assert sim.calls == [("macro", {"steps": steps})]


def test_injector_rejects_invalid_action():
    sim = _Simulator()
    inj = ActionInjector(sim)
    res = inj.run({"type": "key", "keys": []})
    assert res["ok"] is False
    assert sim.calls == []
