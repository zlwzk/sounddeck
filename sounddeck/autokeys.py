"""Auto Keys（PTT 自动按键）：播放时自动按下/松开语音软件的按键，带条件判断。"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import sys
import threading
import time
from typing import Callable, Optional

import psutil

_NAMED = {
    "SPACE": 0x20, "ENTER": 0x0D, "TAB": 0x09, "ESC": 0x1B, "ESCAPE": 0x1B, "SHIFT": 0x10,
    "CTRL": 0x11, "ALT": 0x12, "CAPSLOCK": 0x14, "UP": 0x26, "DOWN": 0x28, "LEFT": 0x25,
    "RIGHT": 0x27, "HOME": 0x24, "END": 0x23, "PGUP": 0x21, "PGDN": 0x22, "INS": 0x2D, "DEL": 0x2E,
    "MOUSE3": 0x100 | 3, "MOUSE4": 0x100 | 4, "MOUSE5": 0x100 | 5, "MMOUSE": 0x100 | 3,
}
for _i in range(1, 25):
    _NAMED[f"F{_i}"] = 0x6F + _i
MOUSE_VK = {3: 0x100 | 3, 4: 0x100 | 4, 5: 0x100 | 5}

HOW = ("hold", "before_after")
WHEN = ("always", "fullscreen", "apps_running", "apps_foreground")

user32 = ctypes.WinDLL("user32", use_last_error=True) if sys.platform == "win32" else None


def normalize_key(raw: object) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    key = raw.strip().upper()
    if not key:
        return None
    if len(key) == 1 and ("A" <= key <= "Z" or "0" <= key <= "9"):
        return key
    if key in _NAMED:
        return key
    return None


def vk_code(key: str) -> int:
    if len(key) == 1:
        if "A" <= key <= "Z":
            return ord(key)
        if "0" <= key <= "9":
            return 0x30 + (ord(key) - ord("0"))
    return _NAMED[key]


# ---------- 条件判断 ----------
def foreground_process() -> str:
    try:
        hwnd = user32.GetForegroundWindow()
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return psutil.Process(pid.value).name().lower()
    except Exception:
        return ""


def is_foreground_fullscreen() -> bool:
    try:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False
        rect = wt.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        # 任一显示器被完全覆盖
        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

        hmon = user32.MonitorFromWindow(hwnd, 2)
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        user32.GetMonitorInfoW(hmon, ctypes.byref(mi))
        m = mi.rcMonitor
        return rect.left <= m.left and rect.top <= m.top and rect.right >= m.right and rect.bottom >= m.bottom
    except Exception:
        return False


def running_processes() -> set[str]:
    try:
        return {p.name().lower() for p in psutil.process_iter(["name"])}
    except Exception:
        return set()


class AutoKeys:
    def __init__(self, cfg_getter: Callable[[], dict]) -> None:
        self._cfg_getter = cfg_getter
        self._lock = threading.Lock()
        self._holding: list[str] = []
        self._active_rules: list[dict] = []
        self._tail_timer: Optional[threading.Thread] = None
        self._generation = 0

    # ---- 按键 ----
    @staticmethod
    def _key_event(vk: int, up: bool) -> None:
        if sys.platform != "win32":
            return
        if vk & 0x100:  # 鼠标键
            mouse_event = 0x0008 if vk & 0xF == 4 else (0x0010 if vk & 0xF == 5 else 0x0020)
            up_flag = 0x0002 if (vk & 0xF) == 3 and up else 0
            ctypes.windll.user32.mouse_event(mouse_event if not up else 0, 0, 0, 0, 0)
            if up:
                ctypes.windll.user32.mouse_event(mouse_event << 1 if mouse_event in (0x0002, 0x0008, 0x0020) else 0, 0, 0, 0, 0)
            return
        ctypes.windll.user32.keybd_event(vk, 0, 0x0002 if up else 0, 0)

    def _down(self, vk: int) -> None:
        self._key_event(vk, False)

    def _up(self, vk: int) -> None:
        self._key_event(vk, True)

    # ---- 规则评估 ----
    def _rules(self) -> list[dict]:
        cfg = self._cfg_getter() or {}
        if not cfg.get("enabled", False):
            return []
        out = []
        for r in cfg.get("rules", []):
            if not r.get("enabled", True) or not normalize_key(r.get("key")):
                continue
            out.append(r)
        return out

    def _rule_applies(self, r: dict, by_hotkey: bool) -> bool:
        if r.get("only_hotkey", True) and not by_hotkey:
            return False
        when = r.get("when", "always")
        apps = {a.lower() for a in (r.get("apps") or [])}
        if when == "fullscreen":
            return is_foreground_fullscreen()
        if when == "apps_running":
            return bool(apps & running_processes())
        if when == "apps_foreground":
            return foreground_process() in apps
        return True

    # ---- 对外接口 ----
    def on_play_started(self, by_hotkey: bool, mode: str) -> None:
        with self._lock:
            self._generation += 1
            gen = self._generation
            if self._tail_timer:
                self._tail_timer = None
            if self._holding:
                return  # 已按住（连续播放）
        for r in self._rules():
            if not self._rule_applies(r, by_hotkey):
                continue
            vk = vk_code(normalize_key(r["key"]) or "V")
            with self._lock:
                if self._generation != gen:
                    return
                self._down(vk)
                if r.get("how", "hold") == "hold":
                    self._holding.append(r["key"])
                    self._active_rules.append(r)
                else:
                    self._active_rules.append(r)
            if r.get("how", "hold") != "hold":
                time.sleep(0.05)
                self._up(vk)
            time.sleep(float(r.get("lead_ms", 120)) / 1000)

    def on_playback_ended(self) -> None:
        with self._lock:
            self._generation += 1
            holding = list(self._holding)
            self._holding = []
            rules = list(self._active_rules)
            self._active_rules = []
        for key in holding:
            self._up(vk_code(key))
        for r in rules:
            if r.get("how", "hold") == "before_after":
                vk = vk_code(normalize_key(r.get("key")) or "V")
                self._down(vk)
                time.sleep(0.05)
                self._up(vk)

    def shutdown(self) -> None:
        self.on_playback_ended()

    def test_press(self, key: str, hold_ms: int = 300) -> None:
        k = normalize_key(key) or "V"
        vk = vk_code(k)
        self._down(vk)
        time.sleep(hold_ms / 1000)
        self._up(vk)
