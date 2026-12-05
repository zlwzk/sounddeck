"""后端冒烟测试：启动 App（无窗口），测试库/播放/录音/管道。"""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.server import App  # noqa: E402

app = App(Path(__file__).resolve().parents[1] / "tests" / "data")
app.start()
base = f"http://127.0.0.1:{app.port}"


def get(p):
    return json.loads(urllib.request.urlopen(base + p, timeout=10).read())


def post(p, body=None):
    req = urllib.request.Request(base + p, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method="POST")
    try:
        return json.loads(urllib.request.urlopen(req, timeout=60).read())
    except urllib.error.HTTPError as e:
        print("HTTP", e.code, e.read().decode("utf-8", "replace"))
        raise


print("devices:", get("/api/devices")["speakers"], "|", get("/api/devices")["mic"])
print("library cats:", get("/api/library")["categories"])
# 添加测试音
import math, struct, wave, tempfile
tmp = Path(tempfile.gettempdir()) / "sd_smoke.wav"
with wave.open(str(tmp), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<hh", int(8000 * math.sin(2 * math.pi * 330 * t / 48000)), int(8000 * math.sin(2 * math.pi * 330 * t / 48000))) for t in range(48000 * 3)))
r = post("/api/sounds", {"paths": [str(tmp)]})
sid = r["added"][0]["id"]
print("added:", r["added"][0]["title"], r["added"][0]["durationMs"])
post(f"/api/sounds/{sid}/play", {"mode": "both"})
time.sleep(1.2)
st = get("/api/state")
print("state:", st["status"], st["positionMs"], "mode", st["mode"])
# 重命名同步
p = post(f"/api/sounds/{sid}/play", {})  # noop
import urllib.request as u
req = u.Request(base + f"/api/sounds/{sid}", data=json.dumps({"title": "改名测试"}).encode(), headers={"Content-Type": "application/json"}, method="PATCH")
s = json.loads(u.urlopen(req).read())
print("renamed ->", s["title"], Path(s["path"]).name, Path(s["path"]).exists())
# 文件夹扫描
d = Path(tempfile.gettempdir()) / "sd_folder"; d.mkdir(exist_ok=True)
(d / "sub").mkdir(exist_ok=True)
(d / "sub" / "b.mp3").write_bytes(Path(s["path"]).read_bytes())
r = post("/api/folders", {"path": str(d)})
print("folder scan:", r["stats"], "cat:", r["folder"]["categoryId"])
# 管道 RC
from sounddeck.rc_client import send
print("RC IsAlive:", send("IsAlive()"))
print("RC GetVolume:", send("GetVolume()"))
print("RC PlaySound:", send("DoPlaySound(1,true,false)"))
time.sleep(0.5)
print("RC status:", send("GetPlayStatus()"), send("GetTitleText()"))
# TTS
print("tts voices:", len(get("/api/tts/voices")))
# 录音 1.5 秒
post("/api/recording/start", {"source": "speakers"})
time.sleep(1.5)
rec = post("/api/recording/stop", {})
print("recording:", (rec or {}).get("title"), (rec or {}).get("durationMs"))
app.engine.shutdown()
print("OK")
