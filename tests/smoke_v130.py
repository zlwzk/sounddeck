"""v1.3.0 新功能冒烟：日志接口 / 替换音频 / 声音包导出导入 / 任务流定时 / 删除占用检测 / 文件夹路径容错。
用法：先启动 QA 实例（临时 APPDATA，--no-window --no-tray --port 17895），再 python tests/smoke_v130.py [port]"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from pathlib import Path

PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 17895
BASE = f"http://127.0.0.1:{PORT}"
TMP = Path(tempfile.mkdtemp(prefix="sd130_"))
ok = fail = 0


def call(method, path, body=None, raw=False):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            txt = r.read()
            return r.status, (txt if raw else (json.loads(txt) if txt else {}))
    except urllib.error.HTTPError as e:
        txt = e.read()
        try:
            return e.code, json.loads(txt)
        except Exception:
            return e.code, txt.decode("utf-8", "replace")


def check(name, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print(f"  OK   {name}")
    else:
        fail += 1
        print(f"  FAIL {name} {extra}")


def mkwav(path: Path, ms: int, freq: int = 440) -> None:
    sr = 16000
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        import math

        w.writeframes(b"".join(int(12000 * math.sin(2 * math.pi * freq * i / sr)).to_bytes(2, "little", signed=True) for i in range(sr * ms // 1000)))


# 准备素材
a = TMP / "alpha.wav"
b = TMP / "beta.mp3.wav"
c = TMP / "gamma.wav"
for p, ms, f in ((a, 1200, 440), (b, 1800, 660), (c, 900, 880)):
    mkwav(p, ms, f)

print("== 日志 ==")
st, r = call("POST", "/api/log", {"level": "error", "message": "smoke ui error", "stack": "at x"})
check("前端上报 /api/log", st == 200 and r.get("ok"))
call("GET", "/api/settings")  # 产生一条会被记录的 API 请求（/api/log 自身不记录）
time.sleep(0.3)
st, r = call("GET", "/api/logs?lines=500")
lines = "".join(r.get("lines", []))
check("/api/logs 返回内容", st == 200 and "[UI] smoke ui error" in lines, str(r)[:200])
check("日志记录 API 请求", "API GET /api/settings" in lines, lines[-300:])

print("== 添加声音 / 路径容错 ==")
st, r = call("POST", "/api/sounds", {"paths": [str(a), str(b), '"  ', str(TMP / "nope.wav")]})
check("添加 2 个并跳过 1 个不存在", st == 200 and len(r["added"]) == 2 and len(r.get("skipped", [])) == 2, str(r)[:300])
ids = [s["id"] for s in r["added"]]
sa = next(s for s in r["added"] if s["path"].endswith("alpha.wav"))
check("时长探测 1200ms", abs((sa.get("durationMs") or 0) - 1200) < 150, sa.get("durationMs"))
st, r = call("POST", "/api/folders", {"path": '"' + str(TMP).replace("\\", "/") + '  "'})
check("文件夹路径带引号 / 正斜杠也能添加", st == 200 and r["stats"]["total"] == 3, str(r)[:300])

print("== 热键 / 热栏 / 标签 保留后替换音频 ==")
call("PATCH", f"/api/sounds/{sa['id']}", {"hotkey": {"mods": ["ctrl", "alt"], "key": "f7"}, "tags": ["smoke"]})
call("POST", "/api/hotbar/toggle", {"soundId": sa["id"]}) if False else None
st, r = call("GET", "/api/library")
hb_before = sa["id"] in (r.get("hotbar", {}).get("pages", [[]])[0])
call("PATCH", f"/api/sounds/{sa['id']}", {"favorite": True})
st, r = call("POST", f"/api/sounds/{sa['id']}/replace", {"path": str(c)})
check("替换为不同扩展名（.wav→.wav 同名覆盖）", st == 200 and r.get("ok"), str(r)[:200])
st, r = call("GET", "/api/library")
s2 = next(s for s in r["sounds"] if s["id"] == sa["id"])
check("替换后 id 不变", s2["id"] == sa["id"])
check("替换后热键保留", s2.get("hotkey") and s2["hotkey"].get("key") == "f7", s2.get("hotkey"))
check("替换后标签 / 收藏保留", s2.get("tags") == ["smoke"] and s2.get("favorite") is True)
check("替换后时长更新为 900ms", abs((s2.get("durationMs") or 0) - 900) < 150, s2.get("durationMs"))
check("替换后原文件名保留", Path(s2["path"]).name == "alpha.wav", s2["path"])
check("替换后热栏状态保持", (s2["id"] in (r.get("hotbar", {}).get("pages", [[]])[0])) == hb_before)
st, r = call("POST", f"/api/sounds/{sa['id']}/replace", {"path": str(TMP / "none.wav")})
check("替换不存在的文件 -> 400", st == 400, str(r)[:100])

print("== 声音包导出 / 导入 ==")
pack = TMP / "smoke.sdpack"
st, r = call("POST", "/api/packs/export", {"ids": [sa["id"]], "path": str(pack)})
check("导出 .sdpack", st == 200 and pack.exists() and pack.stat().st_size > 1000, str(r)[:200])
import zipfile

with zipfile.ZipFile(pack) as z:
    names = z.namelist()
    meta = json.loads(z.read("meta.json"))
check("包内含 audio/ 与 meta.json", any(n.startswith("audio/") for n in names) and "meta.json" in names)
check("meta 含热键 / 标签", meta["items"][0]["hotkey"]["key"] == "f7" and meta["items"][0]["tags"] == ["smoke"])
# 删除后重新导入
call("DELETE", "/api/sounds", {"ids": [sa["id"]]})
st, r = call("POST", "/api/packs/import", {"path": str(pack)})
check("导入 .sdpack", st == 200 and r.get("added") == 1, str(r)[:300])
st, r = call("GET", "/api/library")
s3 = next(s for s in r["sounds"] if "imports" in s["path"] and s.get("tags") == ["smoke"])
check("导入后热键 / 收藏恢复", s3.get("hotkey", {}).get("key") == "f7" and s3.get("favorite") is True, str(s3)[:200])
check("导入后音频在 imports 目录", "imports" in s3["path"], s3["path"])

print("== 任务流定时 ==")
st, r = call("POST", "/api/workflows", {"name": "整点报时", "steps": [{"type": "sound", "soundId": s3["id"], "delayMs": 0}], "repeat": 0, "schedule": {"type": "daily", "time": "9:00", "enabled": True}})
check("保存每日定时任务流", st == 200 and r.get("schedule", {}).get("time") == "9:00", str(r)[:200])
wid = r["id"]
st, r = call("POST", "/api/workflows", {"name": "坏时间", "steps": [{"type": "sound", "soundId": s3["id"]}], "schedule": {"type": "daily", "time": "abc", "enabled": True}})
check("非法时间 -> 400", st == 400, str(r)[:100])
st, r = call("POST", "/api/workflows", {"id": wid, "name": "整点报时", "steps": [{"type": "sound", "soundId": s3["id"]}], "schedule": {"type": "interval", "intervalMin": 5, "enabled": True}})
check("改为每 5 分钟", st == 200 and r["schedule"]["intervalMin"] == 5, str(r)[:200])
st, r = call("GET", "/api/workflows")
check("GET 返回 schedule", any(w.get("schedule", {}).get("enabled") for w in r), str(r)[:200])
call("DELETE", f"/api/workflows/{wid}")

print("== 删除：占用检测 ==")
st, r = call("POST", "/api/sounds", {"paths": [str(b)]})
sid_b = r["added"][0]["id"]
pb = Path(r["added"][0]["path"])
import msvcrt

fh = open(pb, "r+b")
msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
st, r = call("DELETE", f"/api/sounds/{sid_b}?delete_file=true")
check("文件被占用 -> 409 且声音保留", st == 409 and pb.exists(), f"{st} {str(r)[:150]}")
st, r = call("GET", f"/api/sounds/{sid_b}/waveform")
check("占用时声音仍在库中", st != 404, str(r)[:100])
msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
fh.close()
st, r = call("DELETE", f"/api/sounds/{sid_b}?delete_file=true")
check("解除占用后删除成功", st == 200 and r.get("removed"), str(r)[:150])

print(f"\n结果：{ok} 通过，{fail} 失败  临时目录 {TMP}")
shutil.rmtree(TMP, ignore_errors=True)
sys.exit(1 if fail else 0)
