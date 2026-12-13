"""语音按键进程监控：前台进程跟踪 + 按 Profile 自动匹配。

- 周期扫描前台窗口进程；进程名变化时通知上层。
- 依据 Profile 绑定的进程集匹配当前游戏；全局黑/白名单先过滤。
- 无目标进程时清空匹配（可由默认 Profile 兜底），避免桌面误触发。

进程名归一化与 game_profile 口径一致；检测失败不抛异常。
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import threading
import time
from typing import Callable, Optional

from . import logs
from .voice_keys_model import normalize_process

SCAN_INTERVAL = 1.5


class ProcessWatcher:
    def __init__(
        self,
        profiles_getter: Callable[[], list[dict]],
        settings_getter: Callable[[], dict],
        on_match: Callable[[Optional[dict], str], None],
    ) -> None:
        self._profiles_getter = profiles_getter
        self._settings_getter = settings_getter
        self._on_match = on_match
        self._thread: Optional[threading.Thread] = None
        self._stop = threading.Event()
        self._current = ""
        self._matched: Optional[dict] = None
        self._user32 = ctypes.WinDLL("user32", use_last_error=True) if os.name == "nt" else None

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="sd-vk-watch")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        self._thread = None
        self._matched = None

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                name = self._foreground_name()
                if name != self._current:
                    self._current = name
                    self._refresh(name)
            except Exception as exc:  # 监控线程不得崩溃
                logs.warn("语音按键进程监控异常: %s", exc)
            self._stop.wait(SCAN_INTERVAL)

    # ---------- 匹配 ----------

    def match(self, name: str) -> Optional[dict]:
        name = normalize_process(name)
        if not name:
            return None
        settings = self._settings_getter() or {}
        blacklist = [normalize_process(x) for x in (settings.get("blacklist") or [])]
        whitelist = [normalize_process(x) for x in (settings.get("whitelist") or [])]
        if name in blacklist:
            return None
        if whitelist and name not in whitelist:
            return None

        profiles = self._profiles_getter()
        for p in profiles:
            if name in [normalize_process(x) for x in p.get("processes") or []]:
                return p
        default_id = settings.get("defaultProfile") or ""
        if default_id:
            for p in profiles:
                if p.get("id") == default_id:
                    return p
        return None

    def _refresh(self, name: str) -> None:
        matched = self.match(name)
        self._matched = matched
        try:
            self._on_match(matched, name)
        except Exception as exc:
            logs.warn("语音按键匹配回调异常: %s", exc)

    def current_profile(self) -> Optional[dict]:
        return self._matched

    # ---------- 前台进程 ----------

    def _foreground_name(self) -> str:
        if self._user32 is None:
            return ""
        import psutil

        hwnd = self._user32.GetForegroundWindow()
        pid = ctypes.wintypes.DWORD()
        self._user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        try:
            return psutil.Process(pid.value).name()
        except Exception:
            return ""
