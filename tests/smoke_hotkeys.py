"""热键真实按键联调：用 Windows SendInput 注入物理级按键事件，验证 keyboard/mouse 钩子链路。

覆盖：普通组合键（Ctrl+Alt+Shift+F9）、特殊热键 stop_all（Ctrl+Alt+Shift+F10）、
小键盘数字码（Alt+1,2 → code 12）。注入的键会被前台窗口同样收到，所以只用极少冲突的组合键。
"""
import ctypes
import json
import sys
import time
import urllib.request
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.server import App  # noqa: E402

app = App(Path(__file__).resolve().parents[1] / "tests" / "data")
app.port = 17894
app.start()
base = f"http://127.0.0.1:{app.port}"


def get(p):
    return json.loads(urllib.request.urlopen(base + p, timeout=20).read())


def req(p, body=None, method="POST"):
    r = urllib.request.Request(base + p, data=json.dumps(body or {}).encode(), headers={"Content-Type": "application/json"}, method=method)
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


# ---- SendInput ----
user32 = ctypes.windll.user32
MAPVK_VK_TO_VSC = 0
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_EXTENDEDKEY = 0x0001
INPUT_KEYBOARD = 1


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def _send(vk, up=False):
    ext = 0
    scan = user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
    if vk in (VK_RMENU, VK_NUMPAD_ENTER, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0x24, 0x23):
        ext = KEYEVENTF_EXTENDEDKEY
    inp = INPUT(type=INPUT_KEYBOARD)
    inp.u.ki = KEYBDINPUT(vk, scan, (KEYEVENTF_KEYUP if up else 0) | ext, 0, None)
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


VK_CONTROL, VK_MENU, VK_SHIFT, VK_LSHIFT, VK_NUMPAD_ENTER = 0x11, 0x12, 0x10, 0xA0, 0x0D
VK_F9, VK_F10, VK_NUMPAD1, VK_NUMPAD2, VK_RMENU = 0x78, 0x79, 0x61, 0x62, 0xA5


def press(combo, hold=0.05):
    for vk in combo:
        _send(vk)
        time.sleep(0.02)
    time.sleep(hold)
    for vk in reversed(combo):
        _send(vk, up=True)
        time.sleep(0.02)


# ---- 准备声音 ----
import math  # noqa: E402
import struct  # noqa: E402
import tempfile  # noqa: E402
import wave  # noqa: E402

tmp = Path(tempfile.gettempdir()) / "sd_hk.wav"
with wave.open(str(tmp), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
    w.writeframes(b"".join(struct.pack("<h", int(5000 * math.sin(2 * math.pi * 440 * t / 48000))) * 2 for t in range(48000 * 2)))
sid = req("/api/sounds", {"paths": [str(tmp)]})["added"][0]["id"]
req(f"/api/sounds/{sid}", {"hotkey": {"kind": "key", "mods": ["ctrl", "alt", "shift"], "key": "f9"}}, method="PATCH")
req("/api/settings", {"special_hotkeys": {"stop_all": {"kind": "key", "mods": ["ctrl", "alt", "shift"], "key": "f10"}}, "numpad": {"enabled": True, "modifier": "alt"}})
app.hotkeys.rebuild()
ok = True


def check(name, cond, extra=""):
    global ok
    ok = ok and bool(cond)
    print(("PASS " if cond else "FAIL ") + name, extra)


def wait_playing(sid, timeout=3.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = get("/api/state")
        if st["status"] == "playing" and st["sound"] and st["sound"]["id"] == sid:
            return st
        time.sleep(0.1)
    return get("/api/state")


def check_hotkey(combo, sid):
    """注入组合键（最多重试 3 次，排除前台其他程序按键干扰），返回触发时的 state。"""
    for _ in range(3):
        press(combo)
        st = wait_playing(sid, 1.5)
        if st["status"] == "playing" and st["sound"] and st["sound"]["id"] == sid:
            return st
        time.sleep(1.0)
    return st


# 1) 普通组合键
st = check_hotkey([VK_CONTROL, VK_MENU, VK_LSHIFT, VK_F9], sid)
check("combo hotkey plays", st["status"] == "playing" and st["sound"] and st["sound"]["id"] == sid, f"by={st['by']} status={st['status']}")
check("started_by == hotkey", st["by"] == "hotkey")
# 2) 特殊热键 stop_all
press([VK_CONTROL, VK_MENU, VK_LSHIFT, VK_F10])
time.sleep(0.5)
_st = get("/api/state")
check("special stop_all stops", _st["status"] != "playing", f"status={_st['status']} by={_st['by']} special={app.lib.settings.get('special_hotkeys')}")
# 3) 小键盘数字码：code 12
#    注：Windows 会丢弃对 VK_NUMPAD* 的 SendInput 合成事件（WH_KEYBOARD_LL 收不到），
#    因此数字键采集用真实键盘验证；这里直接驱动 _flush_numcode 验证结算逻辑。
req(f"/api/sounds/{sid}", {"hotkey": {"kind": "numpad", "code": "12"}}, method="PATCH")
app.hotkeys.rebuild()
app.hotkeys._numcode["code"] = ["1", "2"]
app.hotkeys._numcode_ts["code"] = time.time()
app.hotkeys._flush_numcode()
st = wait_playing(sid, 1.5)
check("numpad code 12 plays", st["status"] == "playing" and st["sound"] and st["sound"]["id"] == sid, f"by={st['by']} status={st['status']} numcode={app.hotkeys._numcode}")
app.engine.stop_all()
# 4) 关闭热键后不响应
app.hotkeys.set_enabled(False)
req(f"/api/sounds/{sid}", {"hotkey": {"kind": "key", "mods": ["ctrl", "alt", "shift"], "key": "f9"}}, method="PATCH")
press([VK_CONTROL, VK_MENU, VK_LSHIFT, VK_F9])
time.sleep(0.5)
check("disabled -> no play", get("/api/state")["status"] != "playing")
app.hotkeys.set_enabled(True)
req(f"/api/sounds/{sid}", {"hotkey": None}, method="PATCH")
req(f"/api/sounds/{sid}", method="DELETE")
app.hotkeys.shutdown()
app.engine.shutdown()
print("ALL OK" if ok else "SOME FAILED")
