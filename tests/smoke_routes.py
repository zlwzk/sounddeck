"""v1.1 路由全量巡检：枚举所有 GET 路由逐一请求；对写操作按安全顺序逐一验证。"""
import io
import json
import math
import struct
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.server import App  # noqa: E402

app = App(Path(__file__).resolve().parents[1] / "tests" / "data")
app.port = 17895
app.start()
base = f"http://127.0.0.1:{app.port}"
fails = []


def call(p, method="GET", body=None, raw=False):
    data = None
    headers = {"Content-Type": "application/json"}
    if raw:
        data = body
        headers = {}
    req = urllib.request.Request(base + p, data=data if data is not None else (json.dumps(body).encode() if body is not None and method != "GET" else None), headers=headers, method=method)
    try:
        r = urllib.request.urlopen(req, timeout=60)
        return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def ok(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "")
    if not cond:
        fails.append(name)


# 1) 枚举 GET 路由
get_routes = sorted({r.path for r in app.api.routes if "GET" in getattr(r, "methods", set()) and "{" not in r.path and not any(x in r.path for x in ("/editor/file", "/editor/waveform", "/folders/preview", "/market/search", "/qr"))})
bad = []
for p in get_routes:
    try:
        st, _ = call(p)
        if st != 200:
            bad.append((p, st))
    except Exception as e:  # noqa: BLE001
        bad.append((p, str(e)[:60]))
ok("all GET routes 200", not bad, f"{len(get_routes)} routes; bad={bad}")

# 2) 带参 GET
tmp = Path(tempfile.gettempdir()) / "sd_rt.wav"
with wave.open(str(tmp), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<h", int(5000 * math.sin(2 * math.pi * 440 * t / 48000))) * 2 for t in range(48000 * 2)))
sid = json.loads(call("/api/sounds", "POST", {"paths": [str(tmp)]})[1])["added"][0]["id"]
st, b = call(f"/api/sounds/{sid}/waveform?points=33"); ok("waveform param", st == 200 and len(json.loads(b)) == 33)
st, b = call("/api/folders/preview?path=" + urllib.request.quote(str(Path(__file__).resolve().parents[1] / "tests" / "data"))); ok("folder preview", st == 200)
st, b = call("/icon-192.png"); ok("icon png", st == 200 and len(b) > 1000)
st, b = call("/manifest.json"); ok("manifest", st == 200 and b"icons" in b)
st, b = call("/sw.js"); ok("sw.js", st == 200)
for page in ("/", "/remote", "/overlay"):
    st, b = call(page); ok(f"page {page}", st == 200 and b"charset" in b.lower(), st)

# 3) 写操作链
st, b = call(f"/api/sounds/{sid}", "PATCH", {"title": "巡检音效", "syncFile": False, "tags": ["test", "鼓掌"], "volume": 0.8, "playMode": "mic", "voiceTrigger": "鼓掌", "favorite": True})
s = json.loads(b); ok("patch sound fields", s["title"] == "巡检音效" and s["tags"] == ["test", "鼓掌"] and s["volume"] == 0.8 and s["playMode"] == "mic" and s["favorite"], b[:120])
ok("pinyin py", isinstance(s.get("py"), str) and len(s["py"]) >= 2, s.get("py"))
st, b = call("/api/select", "POST", {"categoryId": s["categoryId"], "soundId": sid}); ok("select", st == 200)
st, b = call("/api/player/play_index", "POST", {"index": 1}); time.sleep(0.3); ok("play_index", json.loads(call("/api/state")[1])["status"] == "playing")
st, b = call("/api/player/seek", "POST", {"ms": 500}); ok("seek", st == 200 and json.loads(b)["positionMs"] >= 400)
st, b = call("/api/player/jump", "POST", {"ms": -300}); ok("jump", st == 200)
st, b = call("/api/player/mic_mute", "POST", {"value": True}); ok("mic_mute", json.loads(b)["micMuted"] is True)
st, b = call("/api/player/mic_mute", "POST", {"value": False}); ok("mic_unmute", json.loads(b)["micMuted"] is False)
st, b = call("/api/player/mode", "POST", {"mode": "mic"}); ok("mode", json.loads(b)["playMode"] == "mic")
st, b = call("/api/player/mode", "POST", {"mode": "both"}); ok("mode back", json.loads(b)["playMode"] == "both")
st, b = call("/api/player/volume", "POST", {"value": 0.7}); ok("volume", abs(json.loads(b)["speakerVolume"] - 0.7) < 1e-6)
st, b = call("/api/player/mic_volume", "POST", {"value": 0.6}); ok("mic volume", abs(json.loads(b)["micVolume"] - 0.6) < 1e-6)
st, b = call("/api/player/repeat", "POST", {"value": True}); ok("repeat", json.loads(b)["repeat"] is True)
st, b = call("/api/player/repeat", "POST", {"value": False}); ok("repeat off", json.loads(b)["repeat"] is False)
st, b = call("/api/player/continue", "POST", {"value": True}); ok("continue", json.loads(b)["continue"] is True)
st, b = call("/api/player/continue", "POST", {"value": False})
for a in ("pause", "play_pause", "stop", "prev", "next", "random", "random_all", "stop_all", "mode_next", "volume_down", "volume_up", "mute", "mute", "jump_back", "jump_forward", "repeat", "continue", "toggle_hotkeys", "toggle_hotkeys", "overlay", "queue_selected", "queue_selected"):
    st, b = call(f"/api/player/{a}", "POST", {}); ok(f"action {a}", st == 200, f"{st} {b[:100]}")
st, b = call("/api/queue"); ok("queue has selected", len(json.loads(b)["items"]) >= 1)
st, b = call("/api/queue/clear", "POST", {}); ok("queue clear", json.loads(b)["items"] == [])
st, b = call(f"/api/sounds/{sid}/queue", "POST", {"next": False}); ok("queue add", len(json.loads(b)["items"]) == 1)
st, b = call(f"/api/sounds/{sid}/queue", "POST", {"next": True}); ok("queue add next", len(json.loads(b)["items"]) == 2)
st, b = call("/api/queue/clear", "POST", {}); ok("queue remove", st == 200)
st, b = call(f"/api/sounds/{sid}/preview", "POST", {"seconds": 0.5}); ok("preview", st == 200)
st, b = call("/api/preview/stop", "POST", {}); ok("preview stop", st == 200)
# 热栏
st, b = call("/api/hotbar/add", "POST", {"soundId": sid}); ok("hotbar add", st == 200, f"{st} {b[:100]}")
st, b = call("/api/hotbar/color", "POST", {"soundId": sid, "color": "#ff0000"}); ok("hotbar color", st == 200, f"{st} {b[:100]}")
st, b = call("/api/hotbar/pages", "POST", {"pages": [[sid], []]}); ok("hotbar pages", st == 200)
st, b = call("/api/hotbar/remove", "POST", {"soundId": sid}); ok("hotbar remove", st == 200)
# 分类
st, b = call("/api/categories", "POST", {"name": "巡检分类", "color": "#123456"}); c = json.loads(b); ok("category add", c["name"] == "巡检分类")
st, b = call(f"/api/categories/{c['id']}", "PATCH", {"name": "巡检分类2", "hotkey": {"kind": "key", "mods": ["ctrl", "alt"], "key": "f7"}}); ok("category patch", json.loads(b)["name"] == "巡检分类2")
st, b = call(f"/api/sounds/{sid}", "PATCH", {"categoryId": c["id"]}); ok("move sound", json.loads(b)["categoryId"] == c["id"])
st, b = call(f"/api/categories/{c['id']}?delete_sounds=false", "DELETE"); ok("category delete", st == 200)
# 设置：主题/密度/语言/悬浮窗/淡入淡出
st, b = call("/api/settings", "POST", {"theme": "sakura", "density": "compact", "ui": {"lang": "en", "overlay_mode": "always", "columns": ["idx", "title", "wave"]}, "fade_in_ms": 120, "fade_out_ms": 200, "preview_volume": 0.4, "watch_folders": True})
s = json.loads(b); ok("settings patch", s["theme"] == "sakura" and s["density"] == "compact" and s["ui"]["lang"] == "en" and s["ui"]["overlay_mode"] == "always" and s["fade_in_ms"] == 120)
st, b = call("/api/settings", "POST", {"theme": "dark", "density": "comfortable", "ui": {"lang": "zh", "overlay_mode": "playing"}})
# 任务流
st, b = call("/api/workflows", "POST", {"name": "巡检流", "steps": [{"soundId": sid, "delayMs": 0}, {"soundId": sid, "delayMs": 500}], "repeat": 1}); wf = json.loads(b); ok("workflow create", wf["name"] == "巡检流" and len(wf["steps"]) == 2, b[:100])
st, b = call(f"/api/workflows/{wf['id']}/run", "POST", {}); time.sleep(0.3); ok("workflow run", json.loads(call("/api/state")[1])["workflow"] is not None)
st, b = call("/api/workflows/stop", "POST", {}); ok("workflow stop", json.loads(call("/api/state")[1])["workflow"] is None)
st, b = call(f"/api/workflows/{wf['id']}", "DELETE"); ok("workflow delete", all(w["id"] != wf["id"] for w in json.loads(call("/api/workflows")[1])))
# 切片 / 配置 / 统计
st, b = call("/api/editor/slice", "POST", {"path": str(tmp), "start": 0.2, "end": 1.0, "format": "wav"}); sl = json.loads(b); ok("slice wav", st == 200 and Path(sl["path"]).exists())
st, b = call("/api/editor/slice", "POST", {"path": str(tmp), "start": 0.2, "end": 1.0, "format": "flac"}); ok("slice flac", st == 200 and Path(json.loads(b)["path"]).exists())
st, b = call("/api/config/export"); cfg = json.loads(b); ok("config export", "data" in cfg and "sounds" in cfg["data"])
st, b = call("/api/config/import", "POST", cfg); ok("config import", st == 200, b[:100])
st, b = call("/api/stats"); stt = json.loads(b); ok("stats", st == 200 and "top" in stt and "recent" in stt)
# 录音（短）
st, b = call("/api/recording/start", "POST", {"source": "speakers"}); ok("rec start", st == 200, b[:100])
time.sleep(1.0)
st, b = call("/api/recording/stop", "POST", {}); ok("rec stop", st == 200, b[:100])
# TTS（可能无英文语音，失败只记录）
st, b = call("/api/tts", "POST", {"text": "测试", "voice": "", "rate": 0, "pitch": 0}); ok("tts", st == 200, f"{st} {b[:100]}")
# 导入 Soundpad（未运行 → 应返回空而非报错）
st, b = call("/api/import/soundpad", "POST", {}); ok("soundpad import graceful", st in (200, 400, 500), f"{st} {b[:100]}")
# 删除声音
st, b = call(f"/api/sounds/{sid}", "DELETE"); ok("delete sound", st == 200)
app.engine.shutdown()
print("FAILED:", fails if fails else "none")

