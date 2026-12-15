"""P2 后端健壮性回归（pytest 版）：

1. 响度增益缓存落盘 / 重启恢复；
2. 转码缓存按过期时间与容量清理、残留 .part 清理；
3. 热键冲突检测能识别同一热键被多个对象占用。
"""
from __future__ import annotations

import os
import time
from types import SimpleNamespace

from sounddeck import media
from sounddeck.engine import Engine
from sounddeck.hotkeys import HotkeyManager
from sounddeck.library import Library


def test_loudness_cache_persists(tmp_path):
    e = object.__new__(Engine)
    e.lib = SimpleNamespace(data_dir=tmp_path)
    e._norm_cache = {}
    e._norm_file = tmp_path / "loudness.json"
    e._load_norm_cache()  # 空文件不报错

    e._norm_cache["c:/a.wav"] = (1700000000.0, -18.5, -3.0)
    e._norm_cache["c:/b.wav"] = (1700000001.0, -23.0, -6.0)
    e._save_norm_cache()

    e2 = object.__new__(Engine)
    e2.lib = SimpleNamespace(data_dir=tmp_path)
    e2._norm_cache = {}
    e2._norm_file = tmp_path / "loudness.json"
    e2._load_norm_cache()
    assert e2._norm_cache.get("c:/a.wav") == (1700000000.0, -18.5, -3.0)
    assert e2._norm_cache.get("c:/b.wav") == (1700000001.0, -23.0, -6.0)


def test_cache_cleanup_expired_part_and_capacity(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    cache = media.cache_dir()
    old = cache / "old.opus"
    recent = cache / "recent.opus"
    stale_part = cache / "x.part.opus"
    old.write_bytes(b"0" * (1024 * 1024))
    recent.write_bytes(b"0" * (1024 * 1024))
    stale_part.write_bytes(b"0" * 100)
    old_mtime = time.time() - 30 * 86400
    os.utime(old, (old_mtime, old_mtime))
    part_mtime = time.time() - 2 * 3600
    os.utime(stale_part, (part_mtime, part_mtime))

    res = media.cleanup_cache(max_bytes=4 * 1024 * 1024, max_age_days=14)
    assert not old.exists()
    assert not stale_part.exists()
    assert recent.exists()
    assert "removed" in res

    media.cleanup_cache(max_bytes=512 * 1024, max_age_days=14)
    assert not recent.exists()


def test_hotkey_conflict_detection(tmp_path):
    lib = Library(tmp_path)
    hk = {"kind": "key", "mods": [], "key": "g"}
    a = lib.add_sound("a.wav", title="A")
    lib.set_hotkey(a["id"], hk)
    lib.settings.setdefault("special_hotkeys", {})["stop"] = hk

    hm = object.__new__(HotkeyManager)
    hm.lib = lib
    conflicts = hm.conflicts()
    assert len(conflicts) == 1
    assert len(conflicts[0]["owners"]) == 2
    assert conflicts[0]["label"] == "G"

    lib.settings["special_hotkeys"]["stop"] = {"kind": "key", "mods": ["alt"], "key": "g"}
    assert len(hm.conflicts()) == 0
