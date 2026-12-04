"""ffmpeg 辅助：视频/非原生格式的时长探测与转码缓存（借助 imageio-ffmpeg 自带的 ffmpeg）。"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import threading
import time
from pathlib import Path
from typing import Optional

from .library import NATIVE_EXTS

_LOCK = threading.Lock()
_FFMPEG: Optional[str] = None
# 转码缓存命中 / 未命中计数（长时运行自检用，进程内累计）
_CACHE_STATS = {"hits": 0, "misses": 0}


def cache_stats() -> dict:
    return dict(_CACHE_STATS)


def ffmpeg_exe() -> Optional[str]:
    global _FFMPEG
    if _FFMPEG:
        return _FFMPEG
    with _LOCK:
        if _FFMPEG:
            return _FFMPEG
        try:
            from imageio_ffmpeg import get_ffmpeg_exe

            _FFMPEG = get_ffmpeg_exe()
        except Exception:
            _FFMPEG = None
    return _FFMPEG


def _run(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    exe = ffmpeg_exe()
    if not exe:
        raise RuntimeError("ffmpeg 不可用")
    flags = 0x08000000 if os.name == "nt" else 0  # CREATE_NO_WINDOW
    return subprocess.run([exe, "-hide_banner", "-loglevel", "error", *args], capture_output=True, timeout=timeout, creationflags=flags)


_DUR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+)(?:\.(\d+))?")


def probe_duration(path: str) -> Optional[float]:
    """用 ffmpeg 读取时长（秒）。失败返回 None。"""
    exe = ffmpeg_exe()
    if not exe:
        return None
    try:
        flags = 0x08000000 if os.name == "nt" else 0
        r = subprocess.run([exe, "-hide_banner", "-i", path], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30, creationflags=flags)
        m = _DUR_RE.search(r.stderr or "")
        if not m:
            return None
        h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3))
        frac = float("0." + m.group(4)) if m.group(4) else 0.0
        return h * 3600 + mi * 60 + s + frac
    except Exception:
        return None


def cache_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "SoundDeck" / "cache"
    d.mkdir(parents=True, exist_ok=True)
    return d


def needs_transcode(path: str) -> bool:
    return Path(path).suffix.lower() not in NATIVE_EXTS


def cached_audio(path: str) -> Optional[str]:
    """返回已缓存的转码文件路径（若存在且与源文件 mtime 一致）。"""
    if not needs_transcode(path):
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    key = hashlib.sha1(f"{os.path.normcase(path)}|{int(st.st_mtime)}|{st.st_size}".encode("utf-8")).hexdigest()[:16]
    target = cache_dir() / f"{key}.opus"
    if target.exists() and target.stat().st_size > 1000:
        _CACHE_STATS["hits"] += 1
        return str(target)
    _CACHE_STATS["misses"] += 1
    return None


def transcode_to_cache(path: str, on_progress=None) -> str:
    """把任意媒体文件的音轨转成 Opus 缓存，返回缓存路径。"""
    done = cached_audio(path)
    if done:
        return done
    st = os.stat(path)
    key = hashlib.sha1(f"{os.path.normcase(path)}|{int(st.st_mtime)}|{st.st_size}".encode("utf-8")).hexdigest()[:16]
    target = cache_dir() / f"{key}.opus"
    tmp = cache_dir() / f"{key}.part.opus"
    cmd = ["-y", "-i", path, "-vn", "-map", "a:0?", "-ac", "2", "-ar", "48000", "-c:a", "libopus", "-b:a", "128k", str(tmp)]
    _run(cmd, timeout=1800)
    if not tmp.exists() or tmp.stat().st_size < 1000:
        raise RuntimeError("转码失败：文件可能没有音轨或已损坏")
    os.replace(tmp, target)
    return str(target)


CACHE_MAX_BYTES = 512 * 1024 * 1024  # 转码缓存上限 512MB
CACHE_MAX_AGE_DAYS = 14
_PART_STALE_SECONDS = 3600


def cleanup_cache(max_bytes: int = CACHE_MAX_BYTES, max_age_days: int = CACHE_MAX_AGE_DAYS) -> dict:
    """按过期时间与总容量清理转码缓存；残留 .part 超 1 小时直接删。返回清理统计。"""
    d = cache_dir()
    now = time.time()
    removed_expired = removed_part = removed_overflow = 0
    entries: list[tuple[float, int, Path]] = []
    try:
        files = list(d.iterdir())
    except OSError:
        return {"removed": 0, "bytes": 0}
    for f in files:
        if not f.is_file():
            continue
        try:
            st = f.stat()
        except OSError:
            continue
        age = now - st.st_mtime
        if f.name.endswith(".part.opus"):
            if age > _PART_STALE_SECONDS:
                try:
                    f.unlink()
                    removed_part += 1
                except OSError:
                    pass
            continue
        if age > max_age_days * 86400:
            try:
                f.unlink()
                removed_expired += 1
            except OSError:
                pass
            continue
        entries.append((st.st_mtime, st.st_size, f))

    total = sum(e[1] for e in entries)
    entries.sort(key=lambda e: e[0])  # 最旧的优先淘汰
    for _mt, size, f in entries:
        if total <= max_bytes:
            break
        try:
            f.unlink()
            total -= size
            removed_overflow += 1
        except OSError:
            pass
    return {"removed": removed_expired + removed_part + removed_overflow, "expired": removed_expired, "part": removed_part, "overflow": removed_overflow, "bytes": total}


def encode_pcm(wav_path: str, fmt: str, out_path: str) -> str:
    """WAV → mp3/m4a/wav。"""
    fmt = (fmt or "wav").lower()
    if fmt == "wav":
        if Path(out_path).resolve() != Path(wav_path).resolve():
            Path(out_path).write_bytes(Path(wav_path).read_bytes())
        return out_path
    if fmt == "mp3":
        cmd = ["-y", "-i", wav_path, "-codec:a", "libmp3lame", "-q:a", "2", out_path]
    elif fmt in ("m4a", "aac"):
        cmd = ["-y", "-i", wav_path, "-codec:a", "aac", "-b:a", "192k", out_path]
    elif fmt == "flac":
        cmd = ["-y", "-i", wav_path, "-codec:a", "flac", "-compression_level", "5", out_path]
    elif fmt in ("ogg", "opus"):
        cmd = ["-y", "-i", wav_path, "-codec:a", "libopus", "-b:a", "160k", out_path]
    else:
        raise ValueError(f"不支持的格式: {fmt}")
    _run(cmd, timeout=600)
    return out_path


def run_filter(wav_path: str, flt: str, out_path: Optional[str] = None) -> str:
    """对 WAV 施加 ffmpeg 音频滤镜（原地覆盖或写到 out_path）。"""
    out = out_path or wav_path + ".out.wav"
    _run(["-y", "-i", wav_path, "-af", flt, "-c:a", "pcm_s24le", out], timeout=600)
    if out_path is None:
        os.replace(out, wav_path)
    return out_path or wav_path


def save_wav(path: str, pcm, sample_rate: int, channels: int) -> str:
    """float32 交错 PCM → 16-bit WAV。"""
    import numpy as np
    import wave

    arr = np.asarray(pcm, dtype=np.float32)
    if arr.size % channels:
        arr = arr[: arr.size - arr.size % channels]
    arr = np.clip(arr, -1.0, 1.0)
    # 24-bit PCM：编辑/录音/TTS 中间文件用 24 位，避免多次处理累计量化损失
    pcm24 = (arr * 8388607.0).astype("<i4")
    raw = pcm24.tobytes()
    b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 4)[:, :3]
    with wave.open(path, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(3)
        w.setframerate(sample_rate)
        w.writeframes(b.tobytes())
    return path


def read_wav(path: str) -> tuple["np.ndarray", int, int]:  # noqa: F821
    import numpy as np
    import wave

    with wave.open(path, "rb") as w:
        n, sr, ch, sw = w.getnframes(), w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if sw == 2:
        arr = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v & 0x800000, v - 0x1000000, v)
        arr = v.astype(np.float32) / 8388608.0
    elif sw == 4:
        arr = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        arr = np.frombuffer(raw, dtype=np.uint8).astype(np.float32) / 128.0 - 1.0
    return arr, sr, ch
