"""QA：生成测试音频并加入 QA 实例（端口 17895，临时 APPDATA）。"""
import json, math, struct, sys, urllib.request, wave
from pathlib import Path

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 17895
BASE = f"http://127.0.0.1:{PORT}"
d = Path(__file__).parent / "data" / "qa"
d.mkdir(parents=True, exist_ok=True)


def post(p, body):
    r = urllib.request.Request(BASE + p, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}, method="POST")
    return json.loads(urllib.request.urlopen(r, timeout=60).read())


def make(path, secs, freq):
    sr = 48000
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(2 * math.pi * freq * t / sr))) * 2 for t in range(int(sr * secs))))


lib = json.loads(urllib.request.urlopen(BASE + "/api/library").read())
have = {s["title"] for s in lib["sounds"]}
for i in range(3):
    t = f"qa_sound_{i}"
    if t in have:
        continue
    p = d / f"{t}.wav"
    make(p, 1.0 + i, 440 + i * 100)
    print(post("/api/sounds", {"paths": [str(p)], "title": t}))
print("sounds:", [s["title"] for s in json.loads(urllib.request.urlopen(BASE + "/api/library").read())["sounds"]])
