"""闪退复现/压力测试：独立进程启动 SoundDeck（无窗口无托盘），并发执行 播放/波形/编辑覆盖/扫描/删除/重新添加。
用法：python tests/stress_delete.py [轮数] [端口]；进程若以负退出码结束（如 -1073741819 = 0xC0000005）即为原生崩溃。"""
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

ROOT = Path(r"E:\DoubaoProjects\sounddeck")
ROUNDS = int(sys.argv[1]) if len(sys.argv) > 1 else 25
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 17899
BASE = f"http://127.0.0.1:{PORT}"
appdata = Path(tempfile.mkdtemp(prefix="sd_stress_"))
env = dict(os.environ, APPDATA=str(appdata), PYTHONPATH=str(ROOT), PYTHONIOENCODING="utf-8")
log = open(appdata / "proc.log", "w", encoding="utf-8")
proc = subprocess.Popen([str(ROOT / ".venv/Scripts/python.exe"), "-m", "sounddeck", "--no-window", "--no-tray", "--port", str(PORT)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
print("pid", proc.pid, "appdata", appdata)


def req(p, body=None, method=None, timeout=60):
    r = urllib.request.Request(BASE + p, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"}, method=method or ("POST" if body is not None else "GET"))
    try:
        return json.loads(urllib.request.urlopen(r, timeout=timeout).read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode("utf-8", "replace")[:200]}
    except (ConnectionError, OSError) as e:
        return {"_dead": str(e)}


for _ in range(100):
    try:
        urllib.request.urlopen(BASE + "/api/library", timeout=0.5).read()
        break
    except Exception:
        if proc.poll() is not None:
            print("进程启动即退出", proc.returncode); sys.exit(2)
        time.sleep(0.2)


def make_wav(path, secs, freq, sr=48000):
    if os.environ.get("SD_SETTINGS"):
        print("settings:", req("/api/settings", json.loads(os.environ["SD_SETTINGS"])))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(2 * math.pi * freq * t / sr))) * 2 for t in range(int(sr * secs))))


files = []
for i in range(8):
    p = appdata / f"s{i}.wav"; make_wav(p, 1.5 + i * 0.7, 300 + i * 60); files.append(str(p))
stop = threading.Event()


def spam_wave():
    while not stop.is_set():
        try:
            lib = req("/api/library")
            for s in lib.get("sounds", []):
                req(f"/api/sounds/{s['id']}/waveform?points=48")
                req(f"/api/editor/waveform?path={urllib.request.quote(s['path'])}")
        except Exception:
            pass
        time.sleep(0.05)


def spam_scan():
    while not stop.is_set():
        try:
            req("/api/scan/all", {})
            req("/api/stats")
        except Exception:
            pass
        time.sleep(0.3)


mode = os.environ.get("SD_STRESS", "wave,scan")
ths = [threading.Thread(target=fn, daemon=True) for name, fn in (("wave", spam_wave), ("scan", spam_scan)) if name in mode]
for t in ths: t.start()
print("spam threads:", mode)
ops = 0
skip = set(os.environ.get("SD_SKIP", "").split(","))
def on(name): return name not in skip
t0 = time.time()
for r in range(ROUNDS):
    if proc.poll() is not None:
        break
    for i, f in enumerate(files):
        if not Path(f).exists():
            make_wav(Path(f), 1.5 + i * 0.7, 300 + i * 60)
    added = [req("/api/sounds", {"paths": files}).get("added", 0)]
    lib = req("/api/library")
    sounds = lib.get("sounds", [])
    print(f"round {r}: n={len(sounds)}", flush=True)
    for s in sounds:
        if on("play"): req(f"/api/sounds/{s['id']}/play", {"mode": "speakers"})
        if on("preview"): req(f"/api/sounds/{s['id']}/preview", {"seconds": 1})
        if on("seek"): req(f"/api/player/seek", {"ms": 300})
    ids = [s["id"] for s in sounds]
    if ids:
        if on("rename"): req(f"/api/sounds/{ids[0]}", {"title": f"改名{r}", "syncFile": True}, "PATCH")          # 改名同步源文件
        if on("edit"): req("/api/editor", {"path": sounds[-1]["path"], "op": "gain", "args": {"db": 1}})        # 更换/覆盖音频内容
        if on("scan"): req("/api/scan/all", {})
        if on("delete") and len(ids) >= 5:
            for sid in ids[:3]:
                req(f"/api/sounds/{sid}?delete_file={r % 2 == 0}", None, "DELETE")                   # 播放中删除
            req(f"/api/sounds/{ids[3]}/play", {"mode": "speakers"})
            req(f"/api/sounds/{ids[3]}?delete_file=False", None, "DELETE")
        if on("trash") and len(ids) >= 7: req("/api/sounds", {"ids": ids[4:6], "delete_file": True}, "DELETE")
        req("/api/library")
    ops += 1
    time.sleep(0.2)
stop.set()
time.sleep(1.0)
rc = proc.poll()
print(f"rounds={ops} elapsed={time.time() - t0:.1f}s exit={'RUNNING' if rc is None else rc}")
proc.terminate()
try:
    proc.wait(5)
except Exception:
    proc.kill()
log.close()
txt = (appdata / "proc.log").read_text(encoding="utf-8", errors="replace")
tail = "\n".join([l for l in txt.splitlines() if l.strip()][-15:])
print("---- proc.log tail ----\n" + tail)
if rc is not None and rc != 0:
    print("CRASH" if rc < 0 or rc > 255 else "EXIT_NONZERO")
    sys.exit(1)
shutil.rmtree(appdata, ignore_errors=True)
print("OK")
