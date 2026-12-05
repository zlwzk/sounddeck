"""v1.2 冒烟测试：任务流新步骤、麦克风静音热键、语音提示音联动、更新检查、编辑器新操作、全拼搜索、按触发统计。"""
import json
import math
import os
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
app.port = 17898
app.start()
base = f"http://127.0.0.1:{app.port}"
ok = fail = 0


def check(name, cond, extra=""):
    global ok, fail
    ok += cond
    fail += not cond
    print(f"  {'OK ' if cond else 'FAIL'} {name} {extra}")


def get(p):
    return json.loads(urllib.request.urlopen(base + p, timeout=30).read())


def post(p, body=None, method="POST"):
    req = urllib.request.Request(base + p, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method=method)
    try:
        return json.loads(urllib.request.urlopen(req, timeout=120).read())
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode("utf-8", "replace")}


def make_wav(path, secs, freq=440, silence_mid=0.0, sr=48000):
    frames = []
    for t in range(int(sr * secs)):
        s = math.sin(2 * math.pi * freq * t / sr)
        mid = secs / 2
        if silence_mid and abs(t / sr - mid) < silence_mid / 2:
            s = 0.0
        frames.append(struct.pack("<h", int(6000 * s)) * 2)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes(b"".join(frames))


tmp = Path(tempfile.gettempdir())
for old in [x for x in app.lib.data["sounds"] if x["title"].startswith("sd_v12_") or x["title"] == "按键测试"]:
    app.lib.remove_sound(old["id"]) if hasattr(app.lib, "remove_sound") else None
    if app.lib.sound(old["id"]):
        app.lib.data["sounds"].remove(app.lib.sound(old["id"]))
f1, f2, f3 = tmp / "sd_v12_a.wav", tmp / "sd_v12_b.wav", tmp / "sd_v12_cue.wav"
make_wav(f1, 3.0, 330)
make_wav(f2, 2.0, 660)
make_wav(f3, 0.3, 880)
s = {x["title"]: x for x in [post("/api/sounds", {"paths": [str(p)]})["added"][0] for p in (f1, f2, f3)]}
A, B, CUE = s["sd_v12_a"], s["sd_v12_b"], s["sd_v12_cue"]

print("1 全拼搜索")
check("py 含全拼", " " in A["py"].strip() and A["py"].split(" ")[-1] == "sd_v12_a", A["py"])
t = post("/api/sounds", {"paths": [str(f1)]})
lib = app.lib
lib.data["sounds"][-1]["title"] = "按键测试"
lib.data["sounds"][-1]["py"] = ""
lib.ensure_py()
check("中文全拼可搜", any(x["title"] == "按键测试" for x in lib.search("anjian")), [x["py"] for x in lib.data["sounds"] if x["title"] == "按键测试"])
check("首字母仍可搜", any(x["title"] == "按键测试" for x in lib.search("ajcs")))

print("2 麦克风静音热键动作")
from sounddeck.hotkeys import SPECIAL_ACTIONS  # noqa: E402
check("SPECIAL_ACTIONS 含 mic_mute", "mic_mute" in SPECIAL_ACTIONS)
before = app.engine.mic_muted
app.handle_action("mic_mute")
check("动作切换 mic_muted", app.engine.mic_muted == (not before))
app.handle_action("mic_mute")

print("3 任务流新步骤")
bad = post("/api/workflows", {"name": "坏", "steps": [{"type": "explode"}]})
check("非法步骤 400", bad.get("_status") == 400, bad.get("_body", "")[:60])
wf = post("/api/workflows", {"name": "v12流", "steps": [
    {"type": "volume", "target": "speakers", "volume": 0.5, "delayMs": 0},
    {"type": "mode", "mode": "speakers", "delayMs": 0},
    {"type": "sound", "soundId": B["id"], "delayMs": 100},
    {"type": "stop_all", "delayMs": 0},
    {"type": "random", "delayMs": 0},
]})
check("保存成功", "id" in wf, str(wf)[:80])
old_vol = app.lib.settings["speaker_volume"]
old_mode = app.lib.settings["play_mode"]
post(f"/api/workflows/{wf['id']}/run")
time.sleep(0.6)
check("音量步骤生效", abs(app.lib.settings["speaker_volume"] - 0.5) < 1e-6, app.lib.settings["speaker_volume"])
check("模式步骤生效", app.lib.settings["play_mode"] == "speakers", app.lib.settings["play_mode"])
for _ in range(80):
    if app.engine.workflow is None:
        break
    time.sleep(0.1)
check("任务流跑完", app.engine.workflow is None)
check("停止步骤后状态 stopped", app.engine.state()["status"] == "stopped" or app.engine.workflow is None)
app.lib.settings["speaker_volume"] = old_vol
app.lib.settings["play_mode"] = old_mode
app.engine.apply_volumes()
post(f"/api/workflows/{wf['id']}", method="DELETE")

print("4 语音激活提示音联动")
calls = []
real = app.engine.play_voice_activation
app.engine.play_voice_activation = lambda: calls.append(1)
from sounddeck.autokeys import AutoKeys  # noqa: E402
ak = AutoKeys(lambda: app.lib.settings.get("autokeys", {}))
ak.on_play_started = lambda *a, **k: None  # 测试中不真正按键
ak.on_playback_ended = lambda: None
app.engine.autokeys = ak
app.lib.settings["voice_activation_sound"] = {"enabled": True, "path": str(f3)}
app.lib.settings["autokeys"] = {"enabled": True, "rules": [{"key": "V", "enabled": True, "when": "always", "only_hotkey": False}]}
app.engine.play_sound(A, "mic", "ui")
time.sleep(0.3)
check("有规则时播放提示音", len(calls) == 1, len(calls))
app.engine.stop_all()
app.lib.settings["autokeys"] = {"enabled": False, "rules": []}
app.engine.play_sound(A, "mic", "ui")
time.sleep(0.3)
check("Auto Keys 关闭时不播", len(calls) == 1, len(calls))
app.engine.stop_all()
app.lib.settings["voice_activation_sound"] = {"enabled": False, "path": ""}
app.engine.play_voice_activation = real

print("5 更新检查")
from sounddeck.server import _ver_tuple  # noqa: E402
check("版本比较", _ver_tuple("1.2.0") > _ver_tuple("1.1.1") > _ver_tuple("1.1.0") and _ver_tuple("1.1.1") == (1, 1, 1))
r = app._check_update(force=True)
check("GitHub 查询", bool(r["status"] == "ok" and r["latest"]), str(r)[:100])
check("1.1.1 < latest 判定", r["update"] == (_ver_tuple(r["latest"]) > _ver_tuple(r["current"])))

print("6 编辑器新操作")


def edit(sound, op, args, out):
    return post("/api/editor", {"path": sound["path"], "op": op, "args": args, "out_path": str(out)})


o = tmp / "sd_v12_speed.wav"
r = edit(A, "speed", {"rate": 1.5}, o)
check("变速 1.5x 时长≈2s", 1.8 < r.get("durationMs", 0) / 1000 < 2.2, r.get("durationMs"))
o = tmp / "sd_v12_pitch.wav"
r = edit(A, "pitch", {"semitones": 4}, o)
check("变调 +4 时长≈3s", 2.7 < r.get("durationMs", 0) / 1000 < 3.3, r.get("durationMs"))
o = tmp / "sd_v12_sil.wav"
f5 = tmp / "sd_v12_gap.wav"
make_wav(f5, 3.0, 330, silence_mid=0.8)
p5 = post("/api/sounds", {"paths": [str(f5)]})["added"][0]
r = edit(p5, "remove_silence", {"threshold_db": -40, "min_ms": 200, "pad_ms": 40}, o)
check("去静音 变短", 2100 < r.get("durationMs", 9999) < 2600, r.get("durationMs"))
o = tmp / "sd_v12_edge.wav"
f4 = tmp / "sd_v12_pad.wav"
make_wav(f4, 3.0, 440)
import sounddeck.media as media  # noqa: E402
import numpy as np  # noqa: E402
arr, sr, ch = media.read_wav(str(f4))
pad = np.zeros(int(sr * 0.8) * ch, dtype=np.float32)
media.save_wav(str(f4), np.concatenate([pad, arr, pad]), sr, ch)
p4 = post("/api/sounds", {"paths": [str(f4)]})["added"][0]
r = edit(p4, "trim_silence", {"threshold_db": -45, "pad_ms": 30}, o)
check("裁首尾静音 ≈3s", 2.8 < r.get("durationMs", 0) / 1000 < 3.3, r.get("durationMs"))
o = tmp / "sd_v12_mix.wav"
r = edit(A, "overlay", {"path": str(f2), "offset": 1.5, "gain_db": -6}, o)
check("叠加后 ≥3s", r.get("durationMs", 0) >= 3000, r.get("durationMs"))
x = np.frombuffer(app.engine.bass.decode_all(str(o))[0], dtype=np.float32)
y = np.frombuffer(app.engine.bass.decode_all(A["path"])[0], dtype=np.float32)
n = min(len(x), len(y))
check("叠加段电平更高", float(np.abs(x[int(1.6 * 48000 * 2):int(2.4 * 48000 * 2)]).max()) > float(np.abs(y[int(1.6 * 48000 * 2):int(2.4 * 48000 * 2)]).max()))
den = post("/api/editor", {"path": A["path"], "op": "overlay", "args": {"path": r"C:\Windows\win.ini"}, "out_path": str(o)})
check("叠加非法路径 403", den.get("_status") == 403, str(den)[:60])
for p in (o, tmp / "sd_v12_speed.wav", tmp / "sd_v12_pitch.wav", tmp / "sd_v12_sil.wav", tmp / "sd_v12_edge.wav"):
    Path(p).unlink(missing_ok=True)

print("7 按触发方式统计")
app.engine.play_sound(B, "speakers", "hotkey")
time.sleep(0.2)
app.engine.stop_all()
st = get("/api/stats")
check("byTrigger 存在", "byTrigger" in st and any(x["key"] == "hotkey" for x in st["byTrigger"]), str(st.get("byTrigger"))[:80])

print("8 共用行热键")
c2 = app.lib.add_category("v12分类B") if hasattr(app.lib, "add_category") else None
if c2 is None:
    c2 = post("/api/categories", {"name": "v12分类B"})
    c2 = app.lib.category(c2.get("id")) or c2
app.lib.sound(B["id"])["categoryId"] = c2["id"]
c3 = post("/api/categories", {"name": "v12分类C"})
app.lib.sound(A["id"])["categoryId"] = c3["id"]  # A 在 c3 的第 0 行
played = []
real_play = app.hotkeys._play_id
app.hotkeys._play_id = lambda sid: played.append(sid)
app.lib.data["selected_category"] = c2["id"]
app.hotkeys._play_row(A["id"])
a_cat = app.lib.sound(A["id"]).get("categoryId")
src = [s["id"] for s in app.lib.data["sounds"] if s.get("categoryId") == a_cat and not s.get("hidden")]
row = src.index(A["id"]) if A["id"] in src else -1
dst = [s["id"] for s in app.lib.data["sounds"] if s.get("categoryId") == c2["id"]]
expect = dst[row] if 0 <= row < len(dst) else None
check("共用行热键映射到当前分类同一行", bool(played and played[-1] == B["id"] and row == 0), f"row={row} played={played} expect={B['id']}")
app.lib.data["selected_category"] = a_cat
app.hotkeys._play_row(A["id"])
check("同分类时播放原声音", played[-1] == A["id"])
app.hotkeys._play_id = real_play
for sid in (A["id"], B["id"], CUE["id"], p4["id"], p5["id"]):
    post(f"/api/sounds/{sid}", method="DELETE")
for p in (f1, f2, f3, f4, f5):
    Path(p).unlink(missing_ok=True)
print("9 批量删除 / 批量接口")
bt = []
for i in range(3):
    pth = tmp / f"sd_batch_{i}.wav"; make_wav(pth, 0.3, 500 + i * 50)
    bt.append(app.lib.add_sound(str(pth), title=f"sd_batch_{i}"))
bids = [s["id"] for s in bt]
app.lib.data.setdefault("history", []).append({"id": bids[0], "title": "x", "at": 1})
r = post("/api/sounds", {"ids": bids + ["nope"], "delete_file": False}, method="DELETE")
check("批量删除返回 3 个", len(r.get("removed", [])) == 3, str(r))
check("批量删除后库中无残留", not any(app.lib.sound(i) for i in bids))
check("历史幽灵条目被清理", not any(h.get("id") in bids for h in app.lib.data.get("history", [])))
check("不删文件模式下源文件仍在", all(Path(s["path"]).exists() for s in bt))
r2 = post("/api/sounds", {"ids": bids, "delete_file": True}, method="DELETE")
check("重复删除幂等（removed 为空）", r2.get("removed") == [], str(r2))
bad = post("/api/sounds", {"ids": []}, method="DELETE")
check("空 ids 返回 400", bad.get("_status") == 400, str(bad))
bt2 = app.lib.add_sound(str(tmp / "sd_batch_0.wav"), title="sd_batch_del")
r3 = post(f"/api/sounds/{bt2['id']}?delete_file=true", method="DELETE")
check("单条回收站删除仍可用", r3.get("ok") and not Path(bt2["path"]).exists(), str(r3))
check("单条 404", post("/api/sounds/__none__", method="DELETE").get("_status") == 404)
for p in (tmp / "sd_batch_1.wav", tmp / "sd_batch_2.wav"):
    p.unlink(missing_ok=True)
print(f"\nRESULT ok={ok} fail={fail}")
sys.stdout.flush()
os._exit(0 if fail == 0 else 1)
