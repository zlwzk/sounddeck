"""Soundpad 官方 Remote Control 命名管道客户端（仅用于「一键导入 Soundpad 分类」）。"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path

PIPE_NAME = r"\\.\pipe\sp_remote_control"
_k32 = ctypes.WinDLL("kernel32", use_last_error=True) if __import__("os").name == "nt" else None


def send(command: str, timeout: float = 2.0) -> str | None:
    if _k32 is None:
        return None
    handle = _k32.CreateFileW(PIPE_NAME, 0xC0000000, 0, None, 3, 0, None)
    if handle == ctypes.c_void_p(-1).value:
        return None
    try:
        payload = command.encode("utf-8")
        w = wt.DWORD(0)
        if not _k32.WriteFile(handle, payload, len(payload), ctypes.byref(w), None):
            return None
        chunks: list[bytes] = []
        avail = wt.DWORD(0)
        deadline = time.monotonic() + timeout
        last = 0.0
        while time.monotonic() < deadline:
            if _k32.PeekNamedPipe(handle, None, 0, None, ctypes.byref(avail), None) and avail.value:
                buf = ctypes.create_string_buffer(avail.value)
                r = wt.DWORD(0)
                if _k32.ReadFile(handle, buf, avail.value, ctypes.byref(r), None) and r.value:
                    chunks.append(buf.raw[: r.value])
                    last = time.monotonic()
            elif chunks and time.monotonic() - last >= 0.06:
                break
            else:
                time.sleep(0.01)
        return b"".join(chunks).decode("utf-8", "replace") if chunks else None
    finally:
        _k32.CloseHandle(handle)


def is_alive() -> bool:
    r = send("IsAlive()")
    return bool(r and r.startswith("R-200"))


def fetch_categories() -> list[dict]:
    raw = send("GetCategories(True, False)", timeout=4.0)
    if not raw or not raw.startswith("R-200"):
        raise RuntimeError("Soundpad 未运行或未响应")
    xml_text = raw[raw.find("<") :] if "<" in raw else ""
    if not xml_text:
        raise RuntimeError("Soundpad 没有返回分类数据")
    root = ET.fromstring(xml_text)
    out: list[dict] = []

    def walk(el: ET.Element, path_names: list[str]) -> None:
        for child in el:
            tag = child.tag.lower()
            if tag == "category" or (tag.endswith("category") and not tag.endswith("categories")):
                name = child.attrib.get("name") or child.attrib.get("title") or "分类"
                sounds = []
                for snd in child.iter():
                    if snd.tag.lower() == "sound":
                        p = snd.attrib.get("path") or snd.attrib.get("url") or snd.attrib.get("file")
                        title = snd.attrib.get("title") or snd.attrib.get("name")
                        if p:
                            sounds.append({"path": _normalize_path(p), "title": title or Path(p).stem, "artist": snd.attrib.get("artist")})
                out.append({"name": " / ".join(path_names + [name]), "sounds": sounds})
                walk(child, path_names + [name])

    walk(root, [])
    return out


def _normalize_path(p: str) -> str:
    p = p.replace("/", "\\")
    p = re.sub(r"^\\\\\?\\", "", p)
    return p
