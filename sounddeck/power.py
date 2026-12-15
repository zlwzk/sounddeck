"""运行期间保持系统唤醒：阻止 Windows 自动熄屏 / 睡眠。

只在本进程存活期间通知系统"系统与显示正在被使用"；进程退出或显式 stop 后，
由系统恢复原有电源策略。非 Windows 平台为空操作。
"""
from __future__ import annotations

import ctypes
import os
import threading

ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002
# 清除此前线程设定的执行状态
ES_CONTINUOUS = 0x80000000


class KeepAwake:
    """后台周期续期执行状态；stop 后恢复系统电源策略。"""

    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if os.name != "nt":
            return
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(
                ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
            )
        except Exception:
            return
        self._thread = threading.Thread(target=self._loop, daemon=True, name="sd-keep-awake")
        self._thread.start()

    def _loop(self) -> None:
        kernel32 = ctypes.windll.kernel32
        while not self._stop.is_set():
            try:
                kernel32.SetThreadExecutionState(ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
            except Exception:
                return
            self._stop.wait(15)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        try:
            ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        except Exception:
            pass
