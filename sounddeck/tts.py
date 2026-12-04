"""SAPI 文本转语音（Windows 系统语音），输出 WAV 文件。"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Optional


def _coinit() -> None:
    """在工作线程里初始化 COM（STA）。comtypes.client 没有 CoInitialize，必须用 comtypes.CoInitialize。"""
    try:
        import comtypes

        comtypes.CoInitialize()
    except Exception:
        pass


def _couninit() -> None:
    try:
        import comtypes

        comtypes.CoUninitialize()
    except Exception:
        pass


def list_voices() -> list[dict]:
    _coinit()
    try:
        import comtypes.client

        voice = comtypes.client.CreateObject("SAPI.SpVoice")
        out = []
        for i, tok in enumerate(voice.GetVoices()):
            attr = tok.GetAttribute
            out.append(
                {
                    "index": i,
                    "name": attr("Name"),
                    "lang": _lang_name(attr("Language")),
                    "gender": attr("Gender"),
                    "id": tok.Id,
                }
            )
        return out
    except Exception as exc:  # COM 需要在 STA 线程里初始化
        return [{"error": str(exc)}]
    finally:
        _couninit()


def _lang_name(hex: str) -> str:
    try:
        import ctypes

        lcid = int(hex, 16)
        buf = ctypes.create_unicode_buffer(64)
        ctypes.windll.kernel32.GetLocaleInfoW(lcid, 0x02, buf, 64)
        return buf.value
    except Exception:
        return hex


def synth(text: str, out_wav: str, voice_name: str = "", rate: int = 0, pitch: int = 0, volume: int = 100) -> str:
    """同步合成到 WAV（在新线程中执行以保证 COM 初始化干净）。"""
    result: dict = {}

    def work() -> None:
        _coinit()
        try:
            import comtypes.client

            voice = comtypes.client.CreateObject("SAPI.SpVoice")
            if voice_name:
                for tok in voice.GetVoices():
                    if tok.GetAttribute("Name") == voice_name or tok.Id == voice_name:
                        voice.Voice = tok
                        break
            voice.Rate = max(-10, min(10, int(rate)))
            voice.Volume = max(0, min(100, int(volume)))
            stream = comtypes.client.CreateObject("SAPI.SpFileStream")
            stream.Format.Type = 22  # SAFT22kHz16BitMono → 统一 48k 再处理
            from comtypes.gen import SpeechLib  # noqa: F401

            stream.Open(out_wav, 3, False)  # SSFMCreateForWrite=3
            voice.AudioOutputStream = stream
            if pitch:
                xml = f'<pitch middle="{max(-10, min(10, int(pitch)))}">{_xml_escape(text)}</pitch>'
                voice.Speak(xml, 8)  # SVSFParseSsml = 8
            else:
                voice.Speak(text, 0)
            stream.Close()
            result["ok"] = out_wav
        except Exception as exc:
            result["error"] = str(exc)
        finally:
            _couninit()

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout=120)
    if result.get("error"):
        raise RuntimeError(result["error"])
    return out_wav


def _xml_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
