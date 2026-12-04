"""v1.6.0 新能力自动化断言：

- 收藏分组：加入 / 移出；
- 批量标签：追加 / 覆盖 / 移除；
- 播放历史明细：带来源、幽灵条目剔除；
- 声音跨分类移动；
- 适配器注册表与能力门控；
- 本轮收口守卫：pycaw 残留、遥控 alert、UwUpad 试听路由、分级节流。
"""
from __future__ import annotations

from pathlib import Path

import pytest

from sounddeck import adapters
from sounddeck.library import Library

ROOT = Path(__file__).resolve().parents[1]


# ---------- 收藏分组 ----------
def test_fav_group_toggle_add_remove(tmp_path):
    lib = Library(tmp_path)
    a = lib.add_sound("a.wav", title="A")
    b = lib.add_sound("b.wav", title="B")
    g = lib.group_save("好友", "#f5a524")

    assert lib.group_toggle_sound(g["id"], a["id"]) is True
    groups = lib.fav_groups()
    assert a["id"] in groups[0]["soundIds"]
    assert b["id"] not in groups[0]["soundIds"]

    assert lib.group_toggle_sound(g["id"], a["id"]) is False
    assert a["id"] not in lib.fav_groups()[0]["soundIds"]


# ---------- 批量标签 ----------
def test_batch_tags_modes(tmp_path):
    lib = Library(tmp_path)
    a = lib.add_sound("a.wav", title="A")
    b = lib.add_sound("b.wav", title="B")

    assert lib.batch_set_tags([a["id"], b["id"]], ["game"], "set") == 2
    assert lib.sound(a["id"])["tags"] == ["game"]

    assert lib.batch_set_tags([a["id"]], ["podcast"], "add") == 1
    assert lib.sound(a["id"])["tags"] == ["game", "podcast"]

    assert lib.batch_set_tags([a["id"], b["id"]], ["game"], "remove") == 2
    assert lib.sound(a["id"])["tags"] == ["podcast"]
    assert lib.sound(b["id"])["tags"] == []


# ---------- 历史明细 ----------
def test_history_detail_source_and_ghost(tmp_path):
    lib = Library(tmp_path)
    a = lib.add_sound("a.wav", title="A")
    ghost = lib.add_sound("g.wav", title="Ghost")
    lib.add_history(a["id"], "voice")
    lib.add_history(ghost["id"], "ui")
    lib.remove_sounds([ghost["id"]])

    detail = lib.history_detail()
    assert len(detail) == 1
    assert detail[0]["by"] == "voice"
    assert detail[0]["title"] == "A"


# ---------- 跨分类移动 ----------
def test_move_sound_category(tmp_path):
    lib = Library(tmp_path)
    c1 = lib.add_category("音乐")
    c2 = lib.add_category("音效")
    a = lib.add_sound("a.wav", title="A", category_id=c1["id"])
    lib.move_sound(a["id"], c2["id"])
    assert lib.sound(a["id"])["categoryId"] == c2["id"]
    assert a["id"] in [x["id"] for x in lib.sounds_in_category(c2["id"])]


# ---------- 适配器注册表与能力门控 ----------
def test_adapter_registry_and_gating():
    assert "obs" in adapters.available()
    assert "spotify" in adapters.available()

    obs = adapters.get_adapter("obs")
    assert obs.supports("scene_switch")
    with pytest.raises(NotImplementedError):
        obs.play()  # obs 未声明 play 能力

    spotify = adapters.get_adapter("spotify")
    assert spotify.supports("next")
    assert adapters.get_adapter("does-not-exist") is None

    @adapters.register
    class DemoAdapter(adapters.BaseAdapter):
        name = "demo"
        capabilities = {"ping"}

    demo = adapters.get_adapter("demo")
    assert demo is not None and demo.supports("ping")
    with pytest.raises(NotImplementedError):
        demo.stop()


# ---------- 本轮收口守卫 ----------
def test_no_pycaw_left():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    spec = (ROOT / "sounddeck.spec").read_text(encoding="utf-8")
    assert "pycaw" not in req.lower()
    assert "pycaw" not in spec.lower()
    # comtypes 仍在被 TTS 使用，不能误删
    assert "comtypes" in req


def test_remote_no_alert_and_source_badge():
    remote = (ROOT / "sounddeck" / "web" / "remote.html").read_text(encoding="utf-8")
    assert "alert(" not in remote
    assert "src-badge" in remote
    assert "移动到分类" in remote or "Move to category" in remote


def test_uwupad_preview_route_present():
    server = (ROOT / "sounddeck" / "server.py").read_text(encoding="utf-8")
    assert "/api/uwupad/preview/" in server
    assert "_uwu_cdn_bytes" in server


def test_engine_tiered_state_broadcast():
    engine = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
    assert "_state_sig" in engine
    assert "live = self.status == \"playing\" or self.recording" in engine
    assert "_last_state_sig" in engine
