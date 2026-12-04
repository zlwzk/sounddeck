"""P2 后端健壮性回归：

1. 响度增益缓存落盘 / 重启恢复；
2. 转码缓存按过期时间与容量清理、残留 .part 清理；
3. 热键冲突检测能识别同一热键被多个对象占用。
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(r"E:\DoubaoProjects\sounddeck")
sys.path.insert(0, str(ROOT))

from sounddeck import media  # noqa: E402
from sounddeck.engine import Engine  # noqa: E402
from sounddeck.hotkeys import HotkeyManager  # noqa: E402
from sounddeck.library import Library  # noqa: E402

fails = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "")
    if not cond:
        fails.append(name)


# ---------- 1. 响度缓存落盘 ----------
tmp1 = Path(tempfile.mkdtemp(prefix="sd_p2_norm_"))
e = object.__new__(Engine)
e.lib = SimpleNamespace(data_dir=tmp1)
e._norm_cache = {}
e._norm_file = tmp1 / "loudness.json"
e._load_norm_cache()  # 空文件不报错

e._norm_cache["c:/a.wav"] = (1700000000.0, -18.5)
e._norm_cache["c:/b.wav"] = (1700000001.0, -23.0)
e._save_norm_cache()

e2 = object.__new__(Engine)
e2.lib = SimpleNamespace(data_dir=tmp1)
e2._norm_cache = {}
e2._norm_file = tmp1 / "loudness.json"
e2._load_norm_cache()
check("响度缓存落盘后可恢复", e2._norm_cache.get("c:/a.wav") == (1700000000.0, -18.5) and e2._norm_cache.get("c:/b.wav") == (1700000001.0, -23.0))

# ---------- 2. 转码缓存清理 ----------
tmp2 = Path(tempfile.mkdtemp(prefix="sd_p2_cache_"))
os.environ["APPDATA"] = str(tmp2)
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
check("过期缓存被清理", not old.exists())
check("残留 .part 被清理", not stale_part.exists())
check("近期缓存保留", recent.exists())

media.cleanup_cache(max_bytes=512 * 1024, max_age_days=14)
check("超容量后淘汰旧缓存", not recent.exists())
check("清理返回统计字段", "removed" in res)

# ---------- 3. 热键冲突检测 ----------
tmp3 = Path(tempfile.mkdtemp(prefix="sd_p2_hk_"))
lib = Library(tmp3)
hk = {"kind": "key", "mods": [], "key": "g"}
a = lib.add_sound("a.wav", title="A")
lib.set_hotkey(a["id"], hk)
# 特殊动作占用同一热键（跨类型冲突，set_hotkey 不会抢占特殊动作）
lib.settings.setdefault("special_hotkeys", {})["stop"] = hk

hm = object.__new__(HotkeyManager)
hm.lib = lib
conflicts = hm.conflicts()
check("识别出一组跨类型冲突", len(conflicts) == 1)
check("冲突含两个占用对象", len(conflicts[0]["owners"]) == 2 if conflicts else False)
check("冲突标签正确", conflicts[0]["label"] == "G" if conflicts else False)

# 不同热键不应报冲突
lib.settings["special_hotkeys"]["stop"] = {"kind": "key", "mods": ["alt"], "key": "g"}
check("不同热键不误报冲突", len(hm.conflicts()) == 0)

print("\nRESULT ok=%d fail=%d" % (len(fails) == 0 and 1 or 0, len(fails)))
sys.exit(1 if fails else 0)
