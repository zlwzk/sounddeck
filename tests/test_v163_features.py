"""v1.6.3 新能力与收口守卫自动化断言：

- 片段区间（startSec / endSec）持久化、归一与默认补齐；
- 波形磁盘缓存落盘/恢复；
- 悬浮窗自适应路由与前端量高回调；
- 前端波形请求并发上限。
"""
from __future__ import annotations

from pathlib import Path

from sounddeck.library import Library, _seg_sec

ROOT = Path(__file__).resolve().parents[1]


# ---------- 片段区间数值归一 ----------
def test_seg_sec_normalize():
    assert _seg_sec(None) is None
    assert _seg_sec("") is None
    assert _seg_sec("3.5") == 3.5
    assert _seg_sec(0) == 0.0
    assert _seg_sec(-1) is None
    assert _seg_sec("abc") is None


# ---------- 片段区间持久化 ----------
def test_segment_persist_and_clear(tmp_path):
    lib = Library(tmp_path)
    a = lib.add_sound("a.wav", title="A")

    # 新条目默认整段
    assert a["startSec"] is None
    assert a["endSec"] is None

    lib.set_sound_fields(a["id"], {"startSec": "2.5", "endSec": "10"})
    s = lib.sound(a["id"])
    assert s["startSec"] == 2.5
    assert s["endSec"] == 10

    # 清空回整段
    lib.set_sound_fields(a["id"], {"startSec": "", "endSec": None})
    assert s["startSec"] is None
    assert s["endSec"] is None


def test_segment_default_backfill(tmp_path):
    lib = Library(tmp_path)
    b = lib.add_sound("b.wav", title="B")
    b.pop("startSec", None)
    b.pop("endSec", None)
    lib.ensure_py()
    assert b["startSec"] is None
    assert b["endSec"] is None


# ---------- 源码守卫 ----------
def test_waveform_disk_cache_present():
    engine = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
    assert "_wf_file" in engine
    assert "_save_wf_cache" in engine
    assert "waveform.json" in engine
    assert "_seg_end" in engine


def test_overlay_resize_route_present():
    server = (ROOT / "sounddeck" / "server.py").read_text(encoding="utf-8")
    assert "/api/overlay/resize" in server
    app = (ROOT / "sounddeck" / "app.py").read_text(encoding="utf-8")
    assert "def resize" in app


def test_overlay_fit_and_frontend_throttle():
    overlay = (ROOT / "sounddeck" / "web" / "overlay.html").read_text(encoding="utf-8")
    assert "fitOverlay" in overlay
    assert "inset:0" in overlay
    libjs = (ROOT / "sounddeck" / "web" / "app-library.js").read_text(encoding="utf-8")
    assert "length: 3" in libjs


# ---------- v1.6.4：暂停续播回归 + 悬浮窗频谱/热键 ----------
def test_paused_not_treated_as_ended():
    engine = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
    # 监控循环判活必须排除暂停态，否则暂停瞬间被误判结束、解码器被释放
    assert "active_end = bool(dec) and not self.paused" in engine


def test_player_pause_resume_routes_present():
    server = (ROOT / "sounddeck" / "server.py").read_text(encoding="utf-8")
    assert 'action == "pause"' in server
    assert 'action == "resume"' in server


def test_overlay_spectrum_and_hotkey_badge():
    overlay = (ROOT / "sounddeck" / "web" / "overlay.html").read_text(encoding="utf-8")
    assert "s.spectrum" in overlay
    assert 'id="hk"' in overlay
    assert "HK[sid]" in overlay


# ---------- v1.6.5：分类树折叠 + 去除复刻定位 ----------
def test_category_tree_collapse_present():
    libjs = (ROOT / "sounddeck" / "web" / "app-library.js").read_text(encoding="utf-8")
    mainjs = (ROOT / "sounddeck" / "web" / "app-main.js").read_text(encoding="utf-8")
    corejs = (ROOT / "sounddeck" / "web" / "app-core.js").read_text(encoding="utf-8")
    assert "collapsedCats" in libjs and "collapsedCats" in corejs
    assert "data-toggle-cat" in libjs
    assert "data-toggle-cat" in mainjs


def test_no_replica_positioning_copy():
    for f in ["README.md", "sounddeck/__init__.py", "sounddeck/web/app-settings.js"]:
        text = (ROOT / f).read_text(encoding="utf-8")
        assert "全功能复刻" not in text
        assert "复刻 + 升级" not in text


# ---------- v1.6.5：暂停 remove/add + 输出软限幅 ----------
def test_pause_uses_remove_readd():
    engine = (ROOT / "sounddeck" / "engine.py").read_text(encoding="utf-8")
    # decode mixer 源上 PAUSE 位不被接受，暂停改为移除源通道、恢复再挂回
    assert "BASS_Mixer_ChannelRemove(self.dec)" in engine
    assert "BASS_Mixer_StreamAddChannel(self.mixer, self.dec" in engine


def test_output_dynamics_guard_present():
    bass = (ROOT / "sounddeck" / "bass.py").read_text(encoding="utf-8")
    assert "DynamicsGuard" in bass  # 总线动态保护接入输出回调
    dyn = (ROOT / "sounddeck" / "dynamics.py").read_text(encoding="utf-8")
    assert "ceiling" in dyn and "threshold" in dyn


def test_overlay_topmost_route_and_method():
    server = (ROOT / "sounddeck" / "server.py").read_text(encoding="utf-8")
    app = (ROOT / "sounddeck" / "app.py").read_text(encoding="utf-8")
    assert "/api/overlay/topmost" in server
    assert "def set_topmost" in app
    assert "SetWindowPos" in app


def test_overlay_new_widgets_present():
    overlay = (ROOT / "sounddeck" / "web" / "overlay.html").read_text(encoding="utf-8")
    # 标题跑马灯、目录链路、队列列表、置顶/上下首/随机/麦静按钮
    assert "fitTitle" in overlay and "marquee" in overlay
    assert 'id="dir"' in overlay
    assert 'id="qlist"' in overlay and "renderQueue" in overlay
    assert 'id="bPin"' in overlay and 'id="bPrev"' in overlay
    assert 'id="bNext"' in overlay and 'id="bRandom"' in overlay and 'id="bMic"' in overlay
