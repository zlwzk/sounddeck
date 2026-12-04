"""v1.3.3 文件夹库子文件夹分区功能测试（层级保留 / 移动跟随 / 空分类清理）。"""
import sys
import tempfile
import shutil
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.library import Library


def fake_probe(path):
    return {"duration_ms": 1000, "artist": None}


def main():
    tmp = Path(tempfile.mkdtemp(prefix="sd-part-"))
    try:
        lib = Library(tmp / "data")
        root = tmp / "Music"
        (root / "sub1" / "sub2").mkdir(parents=True)
        (root / "sub3").mkdir(parents=True)
        for f in [root / "a.mp3", root / "sub1" / "b.mp3", root / "sub1" / "sub2" / "c.mp3", root / "sub3" / "d.mp3"]:
            f.write_bytes(b"\x00" * 16)
        folder = lib.add_folder(str(root), recursive=True)
        stats = lib.scan_folder(folder, fake_probe)
        assert stats["added"] == 4, stats
        root_cat = folder["categoryId"]

        def sound(name):
            return next(s for s in lib.data["sounds"] if Path(s["path"]).name == name)

        a, b, c, d = sound("a.mp3"), sound("b.mp3"), sound("c.mp3"), sound("d.mp3")
        assert a["categoryId"] == root_cat, "根目录文件应归根分类"
        sub1 = lib.category(b["categoryId"])
        assert sub1 and sub1["name"] == "sub1" and sub1["parentId"] == root_cat, sub1
        sub2 = lib.category(c["categoryId"])
        assert sub2 and sub2["name"] == "sub2" and sub2["parentId"] == sub1["id"], sub2
        sub3 = lib.category(d["categoryId"])
        assert sub3 and sub3["name"] == "sub3" and sub3["parentId"] == root_cat, sub3
        tree = lib.category_tree()
        rootNode = next(n for n in tree if n["id"] == root_cat)
        assert rootNode["count"] == 4, rootNode
        assert {"sub1", "sub3"} <= {ch["name"] for ch in rootNode["children"]}
        assert len(lib.sounds_in_category(root_cat)) == 4
        assert len(lib.sounds_in_category(sub1["id"])) == 2
        print("PARTITION_OK")

        # 移动文件：d.mp3 从 sub3 移到 sub1 → 跟随分区，sub3 空被清理
        shutil.move(str(root / "sub3" / "d.mp3"), str(root / "sub1" / "d.mp3"))
        lib.scan_folder(folder, fake_probe)
        d2 = sound("d.mp3")
        assert d2["categoryId"] == sub1["id"], ("移动跟随", d2["categoryId"], sub1["id"])
        assert lib.category(sub3["id"]) is None, "空 sub3 应被清理"
        print("MOVE_PRUNE_OK")

        # 删除 sub2 的文件 → sub2 清理，sub1 仍有声音保留
        (root / "sub1" / "sub2" / "c.mp3").unlink()
        lib.scan_folder(folder, fake_probe)
        assert lib.category(sub2["id"]) is None, "空 sub2 应被清理"
        assert lib.category(sub1["id"]) is not None, "sub1 仍有声音应保留"
        print("PRUNE_NESTED_OK")
        print("ALL_FOLDER_PARTITION_TESTS_PASSED")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()