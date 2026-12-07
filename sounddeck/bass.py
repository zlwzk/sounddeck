"""BASS / BASSWASAPI / BASSMIX 的 ctypes 轻量封装。

设计目标：
- 同一段音频同时推到「扬声器」与「虚拟麦克风（VB-Cable 等）」两个 WASAPI 端点
- 回环录音（录「听到的声音」）与麦克风录音
- 解码 MP3 / WAV / FLAC / Opus / AAC(M4A) 等；其余格式（视频、OGG、WMA…）由 ffmpeg 推流

多设备输出采用 BASS 官方推荐结构：
    decoder ─▶ master mixer(DECODE) ─▶ splitter ─▶ WASAPI proc(设备A)
                                 └────▶ splitter ─▶ WASAPI proc(设备B)
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import threading
import time
from ctypes import (
    CFUNCTYPE,
    POINTER,
    c_char_p,
    c_double,
    c_float,
    c_int,
    c_ulong,
    c_void_p,
)

c_dword = c_ulong  # Windows DWORD
from pathlib import Path
from typing import Callable, Optional

LIB_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "sounddeck" / "lib" / "bass"
if not LIB_DIR.exists():  # 源码运行时
    LIB_DIR = Path(__file__).resolve().parent / "lib" / "bass"

# ---------------- 常量 ----------------
BASS_OK = 0
BASS_SAMPLE_FLOAT = 0x100
BASS_SAMPLE_MONO = 2
BASS_STREAM_DECODE = 0x200000
BASS_STREAM_PRESCAN = 0x20000
BASS_STREAM_BLOCK = 0x10000
BASS_STREAM_AUTOFREE = 0x40000
BASS_FILEPROCS = None  # 占位，下方定义
BASS_FILE_END = 0
BASS_FILEPOS_START = 0

BASS_DATA_FLOAT = 0x40000000
BASS_DATA_FFT512 = 0x80000200
BASS_DATA_FFT1024 = 0x80000400
BASS_ATTRIB_VOL = 2
BASS_ATTRIB_FREQ = 1
BASS_ATTRIB_PAN = 3
BASS_POS_BYTE = 0

BASS_WASAPI_AUTOFORMAT = 0x2
BASS_WASAPI_BUFFER = 0x4
BASS_WASAPI_EVENT = 0x10
BASS_WASAPI_EXCLUSIVE = 0x1
BASS_DEVICE_ENABLED = 1
BASS_DEVICE_DEFAULT = 2
BASS_DEVICE_INIT = 4
BASS_DEVICE_LOOPBACK = 8
BASS_DEVICE_INPUT = 16
BASS_DEVICE_UNPLUGGED = 32
BASS_DEVICE_DISABLED = 64

BASS_WASAPI_TYPE_NETWORKDEVICE = 0
BASS_WASAPI_TYPE_SPKR = 1
BASS_WASAPI_TYPE_LINELEVEL = 2
BASS_WASAPI_TYPE_HEADPHONES = 3
BASS_WASAPI_TYPE_MICROPHONE = 4
BASS_WASAPI_TYPE_HEADSET = 5
BASS_WASAPI_TYPE_HANDSET = 6
BASS_WASAPI_TYPE_DIGITAL = 7
BASS_WASAPI_TYPE_SPACER = 8
BASS_WASAPI_TYPE_COUNT = 9

BASS_MIXER_CHAN_BUFFER = 0x2000
BASS_MIXER_CHAN_PAUSE = 0x8000
BASS_MIXER_END = 0x10000
BASS_MIXER_NORAMPIN = 0x1000
BASS_SPLIT_SLAVE = 0x1000
BASS_MIXER_LIMIT = 0x4000000  # 防止 mixer 超过设备可接受的处理量

BASS_RECORD_PAUSE = 0x8000
BASS_INPUT_OFF = 0
BASS_INPUT_ON = 0x400000

ERROR_ALREADY = 14
ERROR_DEVICE = 23
ERROR_BUSY = 42
ERROR_INIT = 23
BASS_ERROR_ALREADY = 14


class BASS_DEVICEINFO(ctypes.Structure):
    _fields_ = [
        ("name", c_char_p),
        ("driver", c_char_p),
        ("flags", ctypes.c_uint32),
    ]


class BASS_WASAPI_DEVICEINFO(ctypes.Structure):
    _fields_ = [
        ("name", c_char_p),
        ("id", c_char_p),
        ("type", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("minperiod", c_float),
        ("defperiod", c_float),
        ("mixfreq", ctypes.c_uint32),
        ("mixchans", ctypes.c_uint32),
    ]


class BASS_WASAPI_INFO(ctypes.Structure):
    _fields_ = [
        ("initflags", ctypes.c_uint32),
        ("freq", ctypes.c_uint32),
        ("chans", ctypes.c_uint32),
        ("format", ctypes.c_uint32),
        ("buflen", ctypes.c_uint32),
        ("volmax", c_float),
        ("volmin", c_float),
        ("volstep", c_float),
    ]


class BASS_CHANNELINFO(ctypes.Structure):
    # 必须与 BASS 2.4.18 头文件完全一致（8 个字段，x64 下 40 字节）。
    # 旧定义只有 6 个字段（24 字节），BASS_ChannelGetInfo 会多写 16 字节到 Python 堆上 → 随机崩溃。
    _fields_ = [
        ("freq", ctypes.c_uint32),
        ("chans", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        ("ctype", ctypes.c_uint32),
        ("origres", ctypes.c_uint32),
        ("plugin", ctypes.c_uint32),
        ("sample", ctypes.c_uint32),
        ("filename", c_char_p),
    ]
    # 兼容旧代码：resolution 即 origres
    @property
    def resolution(self) -> int:
        return self.origres


FILECLOSEPROC = CFUNCTYPE(None, c_void_p)
FILEREADPROC = CFUNCTYPE(c_ulong, c_void_p, c_ulong, c_void_p)  # (buffer, length, user)
FILELENPROC = CFUNCTYPE(ctypes.c_uint64, c_void_p)
FILESEEKPROC = CFUNCTYPE(ctypes.c_int, ctypes.c_uint64, c_void_p)  # (offset, user)
WASAPIPROC = CFUNCTYPE(c_dword, c_void_p, c_dword, c_void_p)
RECORDPROC = CFUNCTYPE(ctypes.c_int, c_void_p, c_void_p, c_dword, c_void_p)


class BASS_FILEPROCS(ctypes.Structure):
    _fields_ = [
        ("close", FILECLOSEPROC),
        ("length", FILELENPROC),
        ("read", FILEREADPROC),
        ("seek", FILESEEKPROC),
    ]


def _load(name: str):
    path = LIB_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"BASS 库缺失: {path}")
    try:
        return ctypes.WinDLL(str(path))
    except OSError as exc:  # 32 位 Python 或损坏
        raise OSError(f"无法加载 {path}: {exc}") from exc


class BassError(RuntimeError):
    pass


class _LockedFn:
    """单个 DLL 函数的加锁包装；argtypes/restype 等属性设置透传到真实函数对象。"""

    def __init__(self, fn, lock: threading.RLock) -> None:
        object.__setattr__(self, "_fn", fn)
        object.__setattr__(self, "_lock", lock)

    def __call__(self, *args, **kwargs):
        with self._lock:
            return self._fn(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._fn, name)

    def __setattr__(self, name, value):
        if name in ("_fn", "_lock"):
            object.__setattr__(self, name, value)
        else:
            setattr(self._fn, name, value)


class _LockedDll:
    """给 DLL 加进程级串行锁：BASS 本身不是线程安全的，而本程序会在 asyncio 线程、监视线程、波形/编辑线程里同时调用它。
    所有 Python 侧调用都经此代理串行执行；WASAPI 回调线程（相当于 BASS 的"播放线程"）必须直接用原始 DLL，不得取锁。"""

    def __init__(self, dll, lock: threading.RLock) -> None:
        object.__setattr__(self, "_dll", dll)
        object.__setattr__(self, "_lock", lock)
        object.__setattr__(self, "_cache", {})

    def __getattr__(self, name):
        cache = self._cache
        if name in cache:
            return cache[name]
        attr = getattr(self._dll, name)
        if not callable(attr):
            return attr
        fn = _LockedFn(attr, self._lock)
        cache[name] = fn
        return fn


class Bass:
    """所有 BASS 相关 DLL 的统一入口（进程内单例）。"""

    def __init__(self) -> None:
        self._api = threading.RLock()  # 串行化所有 Python 侧 BASS 调用
        self.bass = _LockedDll(_load("bass.dll"), self._api)
        self.mix = _LockedDll(_load("bassmix.dll"), self._api)
        self.enc = _LockedDll(_load("bassenc.dll"), self._api)
        self.wasapi = _LockedDll(_load("basswasapi.dll"), self._api)
        self.raw = self.bass._dll  # 原始 bass.dll（仅供原生回调线程使用）
        self.plugins: list[int] = []
        self._lock = threading.RLock()
        self._open_files: dict[int, object] = {}
        self._live_procs: dict[tuple[str, int], object] = {}
        self._init()

    # ---------- 基础 ----------
    def _err(self) -> int:
        return ctypes.c_int(self.bass.BASS_ErrorGetCode()).value

    def check(self, ok: int, what: str) -> None:
        if not ok:
            raise BassError(f"{what} 失败: BASS 错误码 {self._err()}")

    def _init(self) -> None:
        # 插件
        for dll in ("bassflac.dll", "bassopus.dll", "bass_aac.dll"):
            try:
                h = self.bass.BASS_PluginLoad(str(LIB_DIR / dll).encode("utf-8"), 0)
                if h:
                    self.plugins.append(h)
            except Exception:
                pass
        # “无声”设备：解码与 mixer 不依赖默认输出
        self.bass.BASS_Init(0, 48000, 0, 0, None)
        self.bass.BASS_SetConfig(5, 1)  # BASS_CONFIG_FLOATDSP? (保持默认) — 5 = BASS_CONFIG_UPDATEPERIOD 不动

        self.bass.BASS_StreamCreateFileUser.argtypes = [
            c_int, c_int, POINTER(BASS_FILEPROCS), c_void_p,
        ]
        self.bass.BASS_StreamCreateFileUser.restype = ctypes.c_uint32
        self.bass.BASS_StreamCreateFile.argtypes = [c_int, c_void_p, ctypes.c_uint64, c_ulong, c_int]
        self.bass.BASS_StreamCreateFile.restype = ctypes.c_uint32
        self.bass.BASS_StreamCreateURL.restype = ctypes.c_uint32
        self.bass.BASS_ChannelGetData.argtypes = [ctypes.c_uint32, c_void_p, c_int]
        self.bass.BASS_ChannelGetData.restype = ctypes.c_int
        self.bass.BASS_ChannelBytes2Seconds.restype = c_double
        self.bass.BASS_ChannelSeconds2Bytes.restype = ctypes.c_uint64
        self.bass.BASS_ChannelSeconds2Bytes.argtypes = [ctypes.c_uint32, c_double]
        self.bass.BASS_ChannelBytes2Seconds.argtypes = [ctypes.c_uint32, ctypes.c_uint64]
        self.bass.BASS_ChannelGetLength.restype = ctypes.c_uint64
        self.bass.BASS_ChannelGetPosition.restype = ctypes.c_uint64
        self.bass.BASS_ChannelSetPosition.argtypes = [ctypes.c_uint32, ctypes.c_uint64, ctypes.c_uint32]
        self.bass.BASS_ChannelSetPosition.restype = c_int
        self.mix.BASS_Mixer_ChannelSetPosition.argtypes = [ctypes.c_uint32, ctypes.c_uint64, ctypes.c_uint32]
        self.mix.BASS_Mixer_ChannelSetPosition.restype = c_int
        self.bass.BASS_ChannelSetAttribute.argtypes = [ctypes.c_uint32, ctypes.c_uint32, c_float]
        self.bass.BASS_ChannelGetAttribute.argtypes = [ctypes.c_uint32, ctypes.c_uint32, POINTER(c_float)]
        self.bass.BASS_ChannelSlideAttribute.argtypes = [ctypes.c_uint32, ctypes.c_uint32, c_float, ctypes.c_ulong]
        self.bass.BASS_ChannelSlideAttribute.restype = c_int
        self.bass.BASS_ChannelSetSync.argtypes = [
            ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64,
            CFUNCTYPE(None, ctypes.c_uint32, ctypes.c_uint32, c_char_p, c_void_p), c_void_p,
        ]
        self.bass.BASS_ChannelSetSync.restype = ctypes.c_uint32
        self.bass.BASS_ChannelGetInfo.argtypes = [ctypes.c_uint32, POINTER(BASS_CHANNELINFO)]
        self.bass.BASS_RecordInit.argtypes = [c_int]
        self.bass.BASS_RecordGetDeviceInfo.argtypes = [ctypes.c_uint32, POINTER(BASS_DEVICEINFO)]
        self.bass.BASS_RecordSetDevice.argtypes = [ctypes.c_uint32]
        self.bass.BASS_RecordGetInputName.argtypes = [c_int]
        self.bass.BASS_RecordGetInputName.restype = c_char_p
        self.bass.BASS_RecordSetInput.argtypes = [c_int, ctypes.c_uint32, c_float]
        self.bass.BASS_RecordStart.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, RECORDPROC, c_void_p]
        self.bass.BASS_RecordStart.restype = ctypes.c_uint32

        self.mix.BASS_Mixer_StreamCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
        self.mix.BASS_Mixer_StreamCreate.restype = ctypes.c_uint32
        self.mix.BASS_Mixer_ChannelGetLevelEx.argtypes = [ctypes.c_uint32, ctypes.POINTER(ctypes.c_float), ctypes.c_float, ctypes.c_uint32]
        self.mix.BASS_Mixer_ChannelGetLevelEx.restype = c_int
        self.mix.BASS_Mixer_StreamAddChannel.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32]
        self.mix.BASS_Mixer_StreamAddChannel.restype = c_int
        self.mix.BASS_Mixer_ChannelRemove.argtypes = [ctypes.c_uint32]
        self.mix.BASS_Mixer_ChannelRemove.restype = c_int
        self.mix.BASS_Split_StreamCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, c_void_p]
        self.mix.BASS_Split_StreamCreate.restype = ctypes.c_uint32
        self.mix.BASS_Mixer_ChannelIsActive.argtypes = [ctypes.c_uint32]
        self.mix.BASS_Mixer_ChannelIsActive.restype = c_int
        self.mix.BASS_Mixer_ChannelFlags.argtypes = [ctypes.c_uint32, ctypes.c_uint32, c_int]
        self.mix.BASS_Mixer_ChannelFlags.restype = ctypes.c_uint32

        self.wasapi.BASS_WASAPI_GetDeviceInfo.argtypes = [ctypes.c_uint32, POINTER(BASS_WASAPI_DEVICEINFO)]
        self.wasapi.BASS_WASAPI_GetDeviceInfo.restype = c_int
        self.wasapi.BASS_WASAPI_Init.argtypes = [
            c_int, c_double, c_float, ctypes.c_uint32, c_float, c_float, WASAPIPROC, c_void_p,
        ]
        self.wasapi.BASS_WASAPI_Init.restype = c_int
        self.wasapi.BASS_WASAPI_Start.argtypes = [c_int]
        self.wasapi.BASS_WASAPI_Stop.argtypes = [c_int]
        self.wasapi.BASS_WASAPI_Free.argtypes = [c_int]
        self.wasapi.BASS_WASAPI_GetData.argtypes = [c_void_p, ctypes.c_uint32]
        self.wasapi.BASS_WASAPI_GetData.restype = c_int
        self.wasapi.BASS_WASAPI_GetLevel.restype = ctypes.c_uint32
        self.wasapi.BASS_WASAPI_GetDevice.restype = c_int
        self.wasapi.BASS_WASAPI_SetDevice.argtypes = [c_int]
        self.wasapi.BASS_WASAPI_GetLevelEx.argtypes = [POINTER(c_float), c_int]
        self.wasapi.BASS_WASAPI_IsStarted.restype = c_int
        self.wasapi.BASS_WASAPI_Lock.argtypes = [c_int]
        self.wasapi.BASS_WASAPI_GetInfo.argtypes = [POINTER(BASS_WASAPI_INFO)]
        self.wasapi.BASS_WASAPI_GetInfo.restype = c_int

    # ---------- 设备枚举 ----------
    @staticmethod
    def _decode(p) -> str:
        if not p:
            return ""
        raw = p if isinstance(p, bytes) else p.encode()
        if b"\x00" in raw[:40]:
            return raw.decode("utf-16-le", "replace").rstrip("\x00")
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.decode("gbk", "replace")

    def wasapi_devices(self) -> list[dict]:
        """WASAPI 端点列表（含回环条目）。id 含 {0.0.1} 的是录制端点，{0.0.0} 的是播放端点；
        带 BASS_DEVICE_LOOPBACK 的是对应播放端点的回环录制条目。"""
        out: list[dict] = []
        i = 0
        info = BASS_WASAPI_DEVICEINFO()
        while self.wasapi.BASS_WASAPI_GetDeviceInfo(i, ctypes.byref(info)):
            dev_id = self._decode(info.id)
            if info.name and dev_id:
                is_loopback = bool(info.flags & BASS_DEVICE_LOOPBACK)
                is_input = bool(info.flags & BASS_DEVICE_INPUT) or "{0.0.1." in dev_id
                out.append(
                    {
                        "index": i,
                        "name": self._decode(info.name),
                        "id": dev_id,
                        "type": info.type,
                        "is_input": is_input,
                        "is_loopback": is_loopback,
                        "default": bool(info.flags & BASS_DEVICE_DEFAULT),
                        "enabled": bool(info.flags & BASS_DEVICE_ENABLED) and not (info.flags & (BASS_DEVICE_UNPLUGGED | BASS_DEVICE_DISABLED)),
                        "mixfreq": info.mixfreq,
                        "mixchans": info.mixchans,
                    }
                )
            i += 1
        return out

    @staticmethod
    def playback_devices(devs: list[dict]) -> list[dict]:
        """可选的播放设备：非录制、非回环、已启用；按 id 去重。"""
        seen: set[str] = set()
        out = []
        for d in devs:
            if d["is_input"] or d["is_loopback"] or not d["enabled"] or d["id"] in seen:
                continue
            seen.add(d["id"])
            out.append(d)
        return out

    @staticmethod
    def loopback_of(devs: list[dict], playback: dict) -> Optional[dict]:
        """找到某播放端点对应的回环录制条目。"""
        for d in devs:
            if d["is_loopback"] and d["id"] == playback["id"]:
                return d
        return None

    def record_devices(self) -> list[dict]:
        out: list[dict] = []
        i = -1
        info = BASS_DEVICEINFO()
        while self.bass.BASS_RecordGetDeviceInfo(i, ctypes.byref(info)):
            if info.name:
                out.append(
                    {
                        "index": i,
                        "name": self._decode(info.name),
                        "default": bool(info.flags & 1),
                        "enabled": bool(info.flags & 2),
                    }
                )
            i -= 1
        return out

    # ---------- 解码 ----------
    def create_decoder(self, path: str, prescan: bool = True) -> int:
        """从内存创建解码流（支持任意 Unicode 路径，且不依赖 FILEPROCS 回调线程，避免偶发卡死/截断）。

        文件字节在流释放前一直持有在 self._live_procs 中。
        """
        with open(path, "rb") as f:
            data = f.read()
        return self.create_decoder_mem(data, prescan)

    def create_decoder_mem(self, data: bytes, prescan: bool = True) -> int:
        flags = BASS_SAMPLE_FLOAT | BASS_STREAM_DECODE | (BASS_STREAM_PRESCAN if prescan else 0)
        buf = ctypes.create_string_buffer(data, len(data))
        with self._api:
            h = self.bass.BASS_StreamCreateFile(1, buf, 0, len(data), flags)
            self.check(h, "加载音频")
            self._live_procs[self._buf_key(h)] = buf  # 防止缓冲区被 GC（BASS 读取期间必须存活）
        return h

    def decode_all(self, path: str) -> tuple[bytes, int, int]:
        """完整解码为 float32 PCM（交错）。返回 (data, sample_rate, channels)。"""
        h = self.create_decoder(path)
        try:
            info = BASS_CHANNELINFO()
            self.bass.BASS_ChannelGetInfo(h, ctypes.byref(info))
            chunks: list[bytes] = []
            buf = ctypes.create_string_buffer(1 << 16)
            while True:
                n = self.bass.BASS_ChannelGetData(h, buf, len(buf))
                if n <= 0:
                    break
                chunks.append(buf.raw[:n])
            return b"".join(chunks), info.freq, info.chans
        finally:
            self.free(h)

    def decode_range(self, path: str, start_s: float, seconds: float) -> tuple[bytes, int, int]:
        h = self.create_decoder(path)
        try:
            info = BASS_CHANNELINFO()
            self.bass.BASS_ChannelGetInfo(h, ctypes.byref(info))
            self.bass.BASS_ChannelSetPosition(h, int(self.bass.BASS_ChannelSeconds2Bytes(h, start_s)), BASS_POS_BYTE)
            need = int(self.bass.BASS_ChannelSeconds2Bytes(h, seconds))
            chunks: list[bytes] = []
            got = 0
            buf = ctypes.create_string_buffer(1 << 16)
            while got < need:
                n = self.bass.BASS_ChannelGetData(h, buf, min(len(buf), need - got))
                if n <= 0:
                    break
                chunks.append(buf.raw[:n])
                got += n
            return b"".join(chunks), info.freq, info.chans
        finally:
            self.free(h)

    def probe(self, path: str) -> Optional[dict]:
        """读取时长/采样率/声道/标签。不支持则返回 None。"""
        try:
            h = self.create_decoder(path)
        except BassError:
            return None
        try:
            info = BASS_CHANNELINFO()
            self.bass.BASS_ChannelGetInfo(h, ctypes.byref(info))
            length = self.bass.BASS_ChannelGetLength(h, BASS_POS_BYTE)
            dur = self.bass.BASS_ChannelBytes2Seconds(h, length)
            tags: dict[str, str] = {}
            for key, code in (("title", 1), ("artist", 2), ("album", 3), ("year", 4), ("comment", 5)):
                p = self.bass.BASS_ChannelGetTags(h, code)
                if p:
                    val = self._decode(p)
                    if val:
                        tags[key] = val
            return {
                "duration": dur,
                "sample_rate": info.freq,
                "channels": info.chans,
                "tags": tags,
            }
        finally:
            self.free(h)

    # ---------- 通用 ----------
    def _buf_key(self, h: int, ctx: str = "main") -> tuple[str, int]:
        """缓冲登记键 = (设备上下文, 句柄)。BASS 句柄按设备分配：主混音走"无声"设备，
        试听走真实输出设备，两者句柄数值可能相同，只用句柄会互相误删缓冲 → BASS 读取已释放内存而崩溃。"""
        return (ctx, h)

    def free(self, h: int, ctx: str = "main") -> None:
        """释放流/采样，并释放其持有的内存缓冲。"""
        # 必须先取出缓冲、再 BASS_StreamFree：BASS 会立刻复用句柄；若先 Free 再 pop，
        # 可能误删另一线程刚用同一句柄登记的新缓冲，导致 BASS 读取已释放内存 → 随机崩溃。
        if not h:
            return
        with self._api:
            buf = self._live_procs.pop(self._buf_key(h, ctx), None)
            try:
                self.bass.BASS_StreamFree(h)
            except Exception:
                pass
            del buf  # Free 返回后 BASS 不再读取，此时才允许回收

    def release_mixer_source(self, mixer: int, dec: int) -> None:
        """从 mixer 移除并释放一个源解码器（需持有 engine.lock 的调用方使用）。
        若该句柄已不在"在册流"表里，说明它早已被释放、甚至被别的线程复用成了另一个流（例如波形解码），
        此时绝不能再 Free —— 否则会释放别人的流并回收别人正在读取的内存缓冲，造成随机崩溃。"""
        if not dec:
            return
        with self._api:
            if self._buf_key(dec) not in self._live_procs:
                return
            try:
                self.mix.BASS_Mixer_ChannelRemove(dec)
            except Exception:
                pass
            self.free(dec)

    def set_volume(self, h: int, v: float) -> None:
        self.bass.BASS_ChannelSetAttribute(h, BASS_ATTRIB_VOL, ctypes.c_float(max(0.0, v)))

    def slide_volume(self, h: int, v: float, ms: float) -> None:
        """在 ms 毫秒内把音量滑到 v（淡入淡出）。"""
        self.bass.BASS_ChannelSlideAttribute(h, BASS_ATTRIB_VOL, ctypes.c_float(max(0.0, v)), int(ms))

    # ---------- 试听（独立线程/独立 BASS 设备上下文，不经过主 mixer，不会被送到麦克风） ----------
    def preview_play(self, path: str, seconds: float, volume: float, stop: threading.Event, fade_ms: int = 120) -> None:
        """在线程内调用：使用系统默认输出设备直接播放前 seconds 秒。"""
        b = self.bass
        with self._api:
            if not getattr(self, "_preview_ready", False):
                b.BASS_Init.restype = c_int
                b.BASS_Init.argtypes = [c_int, ctypes.c_ulong, ctypes.c_ulong, c_void_p, c_void_p]
                if not b.BASS_Init(-1, 48000, 0, 0, None):
                    raise BassError("初始化试听设备失败")
                self._preview_dev = int(b.BASS_GetDevice())  # BASS_Init 只对调用线程生效
                self._preview_ready = True
            # 关键：BASS 的"当前设备"是按线程设置的，新线程默认回到设备 0（无声/主混音）。
            # 不显式切到试听设备，流会建在主混音设备上：既放不出声，句柄还会与主解码器撞号而被误释放 → 崩溃。
            b.BASS_SetDevice(self._preview_dev)
        try:
            self._preview_run(path, seconds, volume, stop, fade_ms)
        finally:
            with self._api:
                b.BASS_SetDevice(0)

    def _preview_run(self, path: str, seconds: float, volume: float, stop: threading.Event, fade_ms: int) -> None:
        b = self.bass
        with open(path, "rb") as f:
            data = f.read()
        buf = ctypes.create_string_buffer(data, len(data))
        flags = BASS_SAMPLE_FLOAT | BASS_STREAM_PRESCAN
        with self._api:
            h = b.BASS_StreamCreateFile(1, buf, 0, len(data), flags)
            if h:
                self._live_procs[self._buf_key(h, "preview")] = buf
        if not h:
            raise BassError("试听解码失败")
        b.BASS_ChannelSetAttribute(h, BASS_ATTRIB_VOL, ctypes.c_float(0.0))
        b.BASS_ChannelPlay(h, True)
        self.slide_volume(h, volume, fade_ms)
        t0 = time.time()
        try:
            while time.time() - t0 < seconds and not stop.is_set():
                if b.BASS_ChannelIsActive(h) == 0:
                    break
                time.sleep(0.03)
            if not stop.is_set():
                self.slide_volume(h, 0.0, 150)
                time.sleep(0.16)
        finally:
            self.free(h, "preview")

    def get_position_s(self, h: int) -> float:
        return self.bass.BASS_ChannelBytes2Seconds(h, self.bass.BASS_ChannelGetPosition(h, BASS_POS_BYTE))

    def set_position_s(self, h: int, pos: float) -> bool:
        return bool(self.bass.BASS_ChannelSetPosition(h, int(self.bass.BASS_ChannelSeconds2Bytes(h, pos)), BASS_POS_BYTE))

    def mixer_set_position_s(self, h: int, pos: float) -> bool:
        """对已加入 mixer 的解码源定位（源需带 BASS_MIXER_REWIND 才能后退）。"""
        return bool(self.mix.BASS_Mixer_ChannelSetPosition(h, int(self.bass.BASS_ChannelSeconds2Bytes(h, pos)), BASS_POS_BYTE))

    def get_length_s(self, h: int) -> float:
        return self.bass.BASS_ChannelBytes2Seconds(h, self.bass.BASS_ChannelGetLength(h, BASS_POS_BYTE))

    def get_tags(self, h: int) -> dict:
        out = {}
        for key, code in (("title", 1), ("artist", 2), ("album", 3)):
            p = self.bass.BASS_ChannelGetTags(h, code)
            if p:
                try:
                    out[key] = self._decode(p)
                except Exception:
                    pass
        return out

    def channel_level(self, h: int) -> float:
        v = self.bass.BASS_ChannelGetLevel(h)
        if v == -1:
            return 0.0
        l = (v & 0xFFFF) / 32768.0
        r = ((v >> 16) & 0xFFFF) / 32768.0
        return max(abs(l), abs(r))

    def source_level(self, source: int, mixer: int | None = None) -> float:
        """取 mixer 中某个源通道的电平。
        注意：不能对 DECODE mixer 调用 BASS_ChannelGetLevel（会消费数据导致播放加速），
        必须用 BASS_Mixer_ChannelGetLevelEx —— 它从 mixer 已处理的数据中取电平，不消费。"""
        m = mixer if mixer is not None else self.mixer
        if not source or not m:
            return 0.0
        lvl = (ctypes.c_float * 2)()
        ok = self.mix.BASS_Mixer_ChannelGetLevelEx(source, lvl, ctypes.c_float(0.02), 0)
        if not ok:
            return 0.0
        return min(1.0, max(abs(lvl[0]), abs(lvl[1])))

    def __del__(self):  # 尽力释放
        try:
            for h in self.plugins:
                self.bass.BASS_PluginFree(h)
        except Exception:
            pass


_bass: Optional[Bass] = None


def get_bass() -> Bass:
    global _bass
    with threading.Lock():
        if _bass is None:
            _bass = Bass()
    return _bass


# ---------------------------------------------------------------------------
# 多设备 WASAPI 输出
# ---------------------------------------------------------------------------
class WasapiOutput:
    """单个 WASAPI 端点的输出：从 splitter 拉取数据填入回调缓冲。"""

    def __init__(self, bass: Bass, device_index: int, splitter: int, proc_user: int) -> None:
        self.bass = bass
        self.device = device_index
        self.splitter = splitter
        self.proc = WASAPIPROC(self._proc)
        self.user = proc_user
        self.initialized = False
        self.volume = 1.0
        self.fed_bytes = 0
        self.peak = 0.0
        self.measure = False  # 由引擎置 True：在回调里顺便计算电平
        self.fft_bins: list[float] = []  # 回调内生成的频谱快照（供前端律动，不再回拉解码通道）
        self._fft_tick = 0

    def init(self) -> None:
        b = self.bass
        ok = b.wasapi.BASS_WASAPI_Init(
            self.device, 0, 0,
            BASS_WASAPI_AUTOFORMAT | BASS_WASAPI_EVENT | BASS_WASAPI_BUFFER,
            0.4, 0.02, self.proc, self.user,
        )
        if not ok and b._err() == BASS_ERROR_ALREADY:
            b.wasapi.BASS_WASAPI_SetDevice(self.device)
            b.wasapi.BASS_WASAPI_Free(self.device)
            ok = b.wasapi.BASS_WASAPI_Init(
                self.device, 0, 0,
                BASS_WASAPI_AUTOFORMAT | BASS_WASAPI_EVENT | BASS_WASAPI_BUFFER,
                0.4, 0.02, self.proc, self.user,
            )
        b.check(ok, f"初始化 WASAPI 设备 {self.device}")
        self.initialized = True
    def start(self) -> None:
        self.bass.wasapi.BASS_WASAPI_Start(self.device)

    def stop(self) -> None:
        self.bass.wasapi.BASS_WASAPI_Stop(self.device)

    def free(self) -> None:
        if self.initialized:
            self.bass.wasapi.BASS_WASAPI_Free(self.device)
            self.initialized = False

    def _update_fft(self, arr, np) -> None:
        """在回调线程内对已填充缓冲做一帧频谱，存快照；不回拉解码通道，避免与输出抢数据。"""
        self._fft_tick += 1
        if self._fft_tick % 5 != 0:
            return
        if arr.size < 32:
            self.fft_bins = []
            return
        frame = arr[:512]
        win = np.hanning(frame.size)
        mag = np.abs(np.fft.rfft(frame * win))
        mag = mag[1:]  # 去掉直流分量
        if mag.size < 3:
            self.fft_bins = []
            return
        buckets = 28
        bands = np.logspace(np.log10(2), np.log10(max(3, mag.size - 1)), buckets + 1).astype(int)
        out: list[float] = []
        for i in range(buckets):
            lo, hi = int(bands[i]), max(int(bands[i]) + 1, int(bands[i + 1]))
            seg = mag[lo:hi]
            v = float(np.sqrt(np.mean(seg * seg))) if seg.size else 0.0
            out.append(round(min(1.0, v * 1.6), 3))
        self.fft_bins = out

    def _proc(self, buffer: c_void_p, length: c_dword, user: c_void_p) -> c_dword:
        # 原生回调线程：直接走原始 DLL，不取锁（否则与主线程的 BASS_WASAPI_Free 互相等待）
        n = self.bass.raw.BASS_ChannelGetData(self.splitter, buffer, length)
        if n == -1:
            n = 0
        self.fed_bytes += length
        if n < length:
            addr = buffer if isinstance(buffer, int) else (buffer.value or 0)
            ctypes.memset(addr + max(n, 0), 0, length - max(n, 0))
        try:
            import numpy as np

            addr = buffer if isinstance(buffer, int) else (buffer.value or 0)
            if n > 0:
                arr = np.frombuffer(
                    (ctypes.c_float * int(n // 4)).from_address(addr), dtype=np.float32
                )
                # 清理 NaN/Inf：坏样本直接送设备会变成爆音/电流杂音
                if not np.all(np.isfinite(arr)):
                    arr[~np.isfinite(arr)] = 0.0
                pk = float(np.abs(arr).max()) if arr.size else 0.0
                # 软限幅：仅在真正接近/超过 0 dBFS 时平滑压缩；正常电平不被 tanh 染色失真
                if pk > 1.0 and arr.size:
                    np.tanh(arr / 0.92, out=arr)
                    arr *= 0.92
                if self.measure:
                    self.peak = pk if pk > self.peak * 0.85 else self.peak * 0.85
                    self._update_fft(arr, np)
            elif self.measure:
                self.peak = 0.0
                self.fft_bins = []
        except Exception:
            pass
        return length


# ---------------------------------------------------------------------------
# 录音
# ---------------------------------------------------------------------------
class LoopbackRecorder:
    """录 WASAPI 端点数据：回环条目 = 录「听到的声音」；录制端点 = 录麦克风。
    数据通过 WASAPIPROC 回调推送（返回 1 继续采集），避免阻塞式 GetData。"""

    def __init__(self, bass: Bass, device_index: int) -> None:
        self.bass = bass
        self.device = device_index
        self.chunks: list[bytes] = []
        self._stop = threading.Event()
        self.proc = WASAPIPROC(self._proc)
        self.info: dict = {}
        self.peak = 0.0
        self._init_flags = 0

    def _proc(self, buffer: c_void_p, length: c_dword, user: c_void_p) -> c_dword:
        if self._stop.is_set() or not buffer:
            return 0
        data = ctypes.string_at(buffer, length)
        self.chunks.append(data)
        try:
            import numpy as np

            arr = np.frombuffer(data, dtype=np.float32)
            if arr.size:
                self.peak = float(np.max(np.abs(arr)))
        except Exception:
            pass
        return 1

    def start(self) -> None:
        last_err = 0
        ok = 0
        for flags, buf, period in (
            (BASS_WASAPI_AUTOFORMAT | BASS_WASAPI_BUFFER, 0.5, 0.0),
            (BASS_WASAPI_AUTOFORMAT, 0.0, 0.0),
        ):
            ok = self.bass.wasapi.BASS_WASAPI_Init(self.device, 0, 0, flags, buf, period, self.proc, None)
            if ok:
                break
            last_err = self.bass._err()
            if last_err == BASS_ERROR_ALREADY:
                self.bass.wasapi.BASS_WASAPI_SetDevice(self.device)
                self.bass.wasapi.BASS_WASAPI_Free(self.device)
                ok = self.bass.wasapi.BASS_WASAPI_Init(self.device, 0, 0, flags, buf, period, self.proc, None)
                if ok:
                    break
        if not ok:
            raise BassError(f"初始化录音失败: BASS 错误码 {last_err}")
        info = BASS_WASAPI_DEVICEINFO()
        self.bass.wasapi.BASS_WASAPI_GetDeviceInfo(self.device, ctypes.byref(info))
        winfo = BASS_WASAPI_INFO()
        self.bass.wasapi.BASS_WASAPI_GetInfo(ctypes.byref(winfo))
        self.info = {"freq": int(winfo.freq or info.mixfreq or 48000), "chans": int(winfo.chans or info.mixchans or 2), "name": self.bass._decode(info.name)}
        self.chunks = []
        self._stop.clear()
        self.bass.wasapi.BASS_WASAPI_Start(self.device)

    def stop(self) -> tuple[bytes, int, int]:
        self._stop.set()
        time.sleep(0.05)
        try:
            self.bass.wasapi.BASS_WASAPI_Stop(self.device)
            self.bass.wasapi.BASS_WASAPI_Free(self.device)
        except Exception:
            pass
        return b"".join(self.chunks), self.info.get("freq", 48000), self.info.get("chans", 2)


def wav_bytes_to_float(data: bytes) -> "numpy.ndarray":  # noqa: F821
    import numpy as np

    return np.frombuffer(data, dtype=np.float32)


if __name__ == "__main__":  # 冒烟测试 + 双路播放
    import time
    import wave
    import struct
    import math
    import tempfile

    b = get_bass()
    print("WASAPI devices:")
    for d in b.wasapi_devices():
        print(" ", d)
    print("Record devices:")
    for d in b.record_devices():
        print(" ", d)
    print("plugins:", b.plugins)

    # 生成 1.5 秒 440Hz 测试音
    tmp = Path(tempfile.gettempdir()) / "sd_test.wav"
    with wave.open(str(tmp), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000)
        frames = b"".join(struct.pack("<hh", int(12000 * math.sin(2 * math.pi * 440 * t / 48000)), int(12000 * math.sin(2 * math.pi * 440 * t / 48000))) for t in range(int(48000 * 1.5)))
        w.writeframes(frames)
    print("probe:", b.probe(str(tmp)))

    devs = b.wasapi_devices()
    plays = b.playback_devices(devs)
    spk = next((d for d in plays if d["default"]), plays[0])
    cable = next((d for d in plays if "CABLE Input" in d["name"]), None)
    targets = [spk] + ([cable] if cable else [])
    print("targets:", [t["name"] for t in targets])

    mixer = b.mix.BASS_Mixer_StreamCreate(48000, 2, BASS_STREAM_DECODE | BASS_SAMPLE_FLOAT)
    dec = b.create_decoder(str(tmp))
    b.mix.BASS_Mixer_StreamAddChannel(mixer, dec, BASS_MIXER_NORAMPIN)
    outs = []
    for t in targets:
        split = b.mix.BASS_Split_StreamCreate(mixer, BASS_STREAM_DECODE, None)
        o = WasapiOutput(b, t["index"], split, 0)
        o.init(); o.start(); outs.append(o)
    t0 = time.time()
    maxlvl = 0.0
    while time.time() - t0 < 2.0:
        lv = b.channel_level(mixer)
        maxlvl = max(maxlvl, lv)
        time.sleep(0.05)
    print("mixer peak level:", round(maxlvl, 3), "pos:", round(b.get_position_s(mixer), 2))
    for o in outs:
        o.stop(); o.free()
    b.bass.BASS_StreamFree(mixer); b.bass.BASS_StreamFree(dec)
    print("DONE")
    time.sleep(0.3)
