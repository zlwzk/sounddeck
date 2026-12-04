"""v1.3.3 文件夹库子文件夹分区功能测试（层级保留 / 移动跟随 / 空分类清理）。"""
from __future__ import annotations

import shutil

from sounddeck.library import Library


def fake_probe(path):
    return {"duration_ms": 1000, "artist": None}


def test_folder_partition_move_and_prune(tmp_path):
    lib = Library(tmp_path / "data")
    root = tmp_path / "Music"
    (root / "sub1" / "sub2").mkdir(parents=True)
    (root / "sub3").mkdir(parents=True)
    for f in [root / "a.mp3", root / "sub1" / "b.mp3", root / "sub1" / "sub2" / "c.mp3", root / "sub3" / "d.mp3"]:
        f.write_bytes(b"\x00" * 16)
    folder = lib.add_folder(str(root), recursive=True)
    stats = lib.scan_folder(folder, fake_probe)
    assert stats["added"] == 4, stats
    root_cat = folder["categoryId"]

    def sound(name):
        return next(s for s in lib.data["sounds"] if __import__("pathlib").Path(s["path"]).name == name)

    a, b, c, d = sound("a.mp3"), sound("b.mp3"), sound("c.mp3"), sound("d.mp3")
    assert a["categoryId"] == root_cat
    sub1 = lib.category(b["categoryId"])
    assert sub1 and sub1["name"] == "sub1" and sub1["parentId"] == root_cat
    sub2 = lib.category(c["categoryId"])
    assert sub2 and sub2["name"] == "sub2" and sub2["parentId"] == sub1["id"]
    sub3 = lib.category(d["categoryId"])
    assert sub3 and sub3["name"] == "sub3" and sub3["parentId"] == root_cat
    tree = lib.category_tree()
    root_node = next(n for n in tree if n["id"] == root_cat)
    assert root_node["count"] == 4
    assert {"sub1", "sub3"} <= {ch["name"] for ch in root_node["children"]}
    assert len(lib.sounds_in_category(root_cat)) == 4
    assert len(lib.sounds_in_category(sub1["id"])) == 2

    # 移动文件：d.mp3 从 sub3 移到 sub1 → 跟随分区，sub3 空被清理
    shutil.move(str(root / "sub3" / "d.mp3"), str(root / "sub1" / "d.mp3"))
    lib.scan_folder(folder, fake_probe)
    d2 = sound("d.mp3")
    assert d2["categoryId"] == sub1["id"]
    assert lib.category(sub3["id"]) is None

    # 删除 sub2 的文件 → sub2 清理，sub1 仍有声音保留
    (root / "sub1" / "sub2" / "c.mp3").unlink()
    lib.scan_folder(folder, fake_probe)
    assert lib.category(sub2["id"]) is None
    assert lib.category(sub1["id"]) is not None
