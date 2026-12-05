"""v1.6.2 快捷键黑名单断言：避开 Alt+F4、Win 组合、系统 / 游戏常用键。"""
from __future__ import annotations

from sounddeck.hotkeys import validate_hotkey


def _key(key, mods=None, kind="key"):
    return {"kind": kind, "key": key, "mods": mods or []}


def test_empty_hotkey_passes():
    assert validate_hotkey(None)[0] is True
    assert validate_hotkey({})[0] is True


def test_alt_f4_blocked():
    ok, reason = validate_hotkey(_key("f4", ["alt"]))
    assert ok is False
    assert "Alt+F4" in reason


def test_win_combo_blocked():
    ok, _ = validate_hotkey(_key("a", ["win"]))
    assert ok is False
    ok, _ = validate_hotkey(_key("f1", ["ctrl", "win"]))
    assert ok is False


def test_bare_system_keys_blocked():
    for k in ("esc", "tab", "f10", "f12", "delete", "backspace", "up", "down", "left", "right", "home", "end", "insert", "page up", "page down", "space"):
        ok, _ = validate_hotkey(_key(k))
        assert ok is False, k


def test_bare_wasd_blocked():
    for k in ("w", "a", "s", "d"):
        ok, _ = validate_hotkey(_key(k))
        assert ok is False, k


def test_modified_combo_passes():
    assert validate_hotkey(_key("w", ["ctrl"]))[0] is True
    assert validate_hotkey(_key("f10", ["alt", "ctrl"]))[0] is True
    assert validate_hotkey(_key("f1"))[0] is True  # F1 不在黑名单
    assert validate_hotkey(_key("g", ["alt", "shift"]))[0] is True


def test_mouse_requires_modifier():
    assert validate_hotkey(_key("4", [], "mouse"))[0] is False
    assert validate_hotkey(_key("4", ["ctrl"], "mouse"))[0] is True
    assert validate_hotkey(_key("3", ["alt"], "mouse"))[0] is True


def test_numpad_passthrough():
    assert validate_hotkey({"kind": "numpad", "code": "12"})[0] is True
