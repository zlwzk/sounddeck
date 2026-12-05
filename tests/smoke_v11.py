"""v1.1 冒烟测试：队列/任务流/统计/切片/预览/波形/配置导入导出/拼音/淡入淡出/多麦。"""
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
app.port = 17893
app.start()
base = f"http://127.0.0.1:{app.port}"


def get(p):
    return json.loads(urllib.request.urlopen(base + p, timeout=20).read())


def post(p, body=None, method="POST"):
    req = urllib.request.Request(base + p, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method=method)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=120).read())
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, p, e.read().decode("utf-8", "replace"))
        raise


# 两个测试音（3s / 4s）
sounds = []
for i, secs in enumerate((3, 4)):
    tmp = Path(tempfile.gettempdir()) / f"sd_v11_{i}.wav"
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * (330 + 200 * i) * t / 48000))) * 2 for t in range(48000 * secs)))
    r = post("/api/sounds", {"paths": [str(tmp)]})
    sounds.append(r["added"][0])
a, b = sounds
print("1 pinyin:", a["title"], "->", a["py"], "| 搜索 ajjd:", [s["title"] for s in app.lib.search("ajjd")])
# 每声音独立音量 / 模式 / 标签
s = post(f"/api/sounds/{a['id']}", {"volume": 0.5, "playMode": "mic", "tags": ["鼓掌", "test"]}, method="PATCH")
print("2 per-sound:", s["volume"], s["playMode"], s["tags"])
# 淡入淡出
post("/api/settings", {"fade_in_ms": 300, "fade_out_ms": 400})
app.engine.play_sound(a, "speakers", "ui")
time.sleep(0.5)
lv1 = app.engine.level()
app.engine.stop()
time.sleep(0.2)
lv2 = app.engine.level()
print("3 fade: playing level", lv1, "after stop(fading) level", lv2, "fading:", len(app.engine._fading))
time.sleep(0.5)
print("  fading reaped:", len(app.engine._fading))
# 队列
post(f"/api/sounds/{b['id']}/queue", {})
post(f"/api/sounds/{a['id']}/queue", {"next": True})
print("4 queue:", [x["title"] for x in get("/api/state")["queue"]])
app.engine.play_sound(b, "speakers", "ui")
t0 = time.time()
while time.time() - t0 < 8 and app.engine.current is not None:
    if app.engine.current and app.engine.current["id"] == a["id"]:
        break
    time.sleep(0.1)
print("  queue auto-advance ->", app.engine.current and app.engine.current["title"])
app.engine.stop_all()
print("  queue after stop_all:", get("/api/state")["queue"])
# 任务流：a -> 延时 1s -> b
wf = post("/api/workflows", {"name": "测试流", "steps": [{"soundId": a["id"], "delayMs": 0}, {"soundId": b["id"], "delayMs": 1000}]})
app.engine.workflow_run(wf["id"])
time.sleep(0.5)
st = get("/api/state")
print("5 workflow running:", st["workflow"], "current:", st["sound"] and st["sound"]["title"])
time.sleep(3.6)
st = get("/api/state")
print("  after a ended: status", st["status"], "workflow", st["workflow"])
time.sleep(2.5)
st = get("/api/state")
print("  after delay: status", st["status"], "current", st["sound"] and st["sound"]["title"])
app.engine.stop_all()
print("  stopped:", get("/api/state")["workflow"])
post(f"/api/workflows/{wf['id']}", method="DELETE")
print("  workflows left:", get("/api/workflows"))
# 预览（不进主通道）
app.engine.preview(b, 1.0)
time.sleep(0.4)
print("6 preview: main dec =", app.engine.dec, "status", app.engine.status)
time.sleep(1.2)
# 切片
sl = post("/api/editor/slice", {"path": b["path"], "start": 0.5, "end": 1.5, "format": "mp3"})
print("7 slice:", Path(sl["path"]).name, round(sl["durationMs"]), "exists", Path(sl["path"]).exists())
# 迷你波形
wfz = get(f"/api/sounds/{b['id']}/waveform?points=40")
print("8 waveform points:", len(wfz), "max", max(wfz))
# 统计
stt = get("/api/stats")
print("9 stats: total", stt["total"], "plays", stt["totalPlays"], "top", stt["top"][0]["title"], "cats", stt["byCategory"])
# 配置导出/导入（合并）
cfg = get("/api/config/export")
n_before = len(app.lib.data["sounds"])
r = post("/api/config/import", cfg)
print("10 config import: before", n_before, "after", r["sounds"])
# watchdog 快照
print("11 watchdog thread:", any(t.name == "sd-watchdog" for t in __import__("threading").enumerate()))
print("12 overlay html:", "SoundDeck" in urllib.request.urlopen(base + "/overlay").read().decode())
print("13 devices:", get("/api/devices")["mics"])
app.engine.shutdown()
print("OK")
