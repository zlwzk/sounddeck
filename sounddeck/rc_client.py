"""Remote Control 命名管道客户端（给 `-rc` 命令行用）。"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import time


def send(command: str, pipe: str = "sounddeck_remote_control", timeout: float = 2.0) -> str | None:
    if ctypes is None or not hasattr(ctypes, "WinDLL"):
        return None
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = k32.CreateFileW(f"\\\\.\\pipe\\{pipe}", 0xC0000000, 0, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return None
    try:
        payload = command.encode("utf-8")
        w = wt.DWORD(0)
        if not k32.WriteFile(handle, payload, len(payload), ctypes.byref(w), None):
            return None
        chunks: list[bytes] = []
        avail = wt.DWORD(0)
        deadline = time.monotonic() + timeout
        last = 0.0
        while time.monotonic() < deadline:
            if k32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None) and avail.value:
                buf = ctypes.create_string_buffer(avail.value)
                r = wt.DWORD(0)
                if k32.ReadFile(handle, buf, avail.value, ctypes.byref(r), None) and r.value:
                    chunks.append(buf.raw[: r.value])
                    last = time.monotonic()
            elif chunks and time.monotonic() - last >= 0.06:
                break
            else:
                time.sleep(0.01)
        return b"".join(chunks).decode("utf-8", "replace").strip() if chunks else None
    finally:
        k32.CloseHandle(handle)
