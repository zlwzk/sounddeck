"""EBU R128 / ITU-R BS.1770 综合响度（LUFS）测量 —— 纯 numpy 实现。

K 加权用频域乘法实现（预加重搁架滤波 + RLB 高通），400ms 块 75% 重叠，
绝对门限 -70 LUFS、相对门限 -10 LU，与 Soundpad 采用的 EBU 128 推荐一致。
"""

from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

ABS_GATE = -70.0
REL_GATE = -10.0


def _to_mono_matrix(data: np.ndarray, channels: int) -> np.ndarray:
    """float32 交错 PCM → shape (n, channels)。"""
    pcm = np.asarray(data, dtype=np.float32)
    if pcm.size % channels:
        pcm = pcm[: pcm.size - pcm.size % channels]
    return pcm.reshape(-1, channels)


def _k_weight_response(n_fft: int, sr: int) -> np.ndarray:
    """返回 K 加权两个双二阶滤波器的联合幅频响应（单边，长度 n_fft//2+1）。"""
    f = np.fft.rfftfreq(n_fft, d=1.0 / sr)
    f[0] = 1e-6
    # 第一级：高频搁架（预加重）  BS.1770 参数（48k 基准，按采样率缩放）
    f0 = 1681.974450955533
    G = 3.999843853973347
    Q = 0.7071752369554196
    K = math.tan(math.pi * f0 / sr)
    Vh = 10 ** (G / 20.0)
    Vb = Vh ** 0.4996667741545416
    a0 = 1.0 + K / Q + K * K
    hb = (Vh + Vb * K / Q + K * K) / a0
    mb = (2.0 * (K * K - Vh)) / a0
    lb = (Vh - Vb * K / Q + K * K) / a0
    # 第二级：RLC 高通
    f0 = 38.13547087602444
    Q = 0.5003270373238773
    K = math.tan(math.pi * f0 / sr)
    a0 = 1.0 + K / Q + K * K
    al = (1.0 + K / Q + K * K) / a0
    ml = 2.0 * (K * K - 1.0) / a0
    ll = (1.0 - K / Q + K * K) / a0
    # 数字域频率响应（w = 2πf/sr）
    w = 2.0 * math.pi * f / sr
    z1 = np.exp(-1j * w)
    z2 = z1 * z1
    h_shelf = np.abs((hb + mb * z1 + lb * z2))
    h_hp = np.abs((al + ml * z1 + ll * z2))
    return (h_shelf * h_hp).astype(np.float32)


@lru_cache(maxsize=8)
def _response_cached(n_fft: int, sr: int) -> np.ndarray:
    return _k_weight_response(n_fft, sr)


def _k_weight(x: np.ndarray, sr: int) -> np.ndarray:
    """对单声道信号做 K 加权（FFT 实现，整段处理）。"""
    n = len(x)
    if n < 64:
        return x
    n_fft = 1 << int(math.ceil(math.log2(n + 1)))
    X = np.fft.rfft(x, n=n_fft)
    H = _response_cached(n_fft, sr)
    y = np.fft.irfft(X * H, n=n_fft)[:n]
    return y.astype(np.float32)


def measure_lufs(data, sr: int, channels: int) -> float:
    """测量综合响度。data 为 float32 交错 PCM（bytes 或 ndarray）。返回 LUFS；静音返回 -inf。"""
    if isinstance(data, (bytes, bytearray)):
        data = np.frombuffer(data, dtype=np.float32)
    mat = _to_mono_matrix(np.asarray(data, dtype=np.float32), max(1, channels))
    n = mat.shape[0]
    block = int(0.4 * sr)
    step = int(0.1 * sr)
    if n < block:
        block = n
        step = max(1, n // 4)
    weights = np.array([1.0, 1.0, 1.41, 1.41], dtype=np.float32)
    ch = mat.shape[1]
    if ch > 4:
        mat = mat[:, :4]
        ch = 4
    weighted = np.stack([_k_weight(mat[:, c], sr) for c in range(ch)], axis=1)
    w = weights[:ch]
    sq = (weighted**2) * w  # (n, ch)
    # 块能量：用累积和快速求每块各通道均值
    cs = np.cumsum(sq, axis=0)
    cs = np.vstack([np.zeros((1, ch), dtype=np.float64), cs])
    starts = np.arange(0, max(1, n - block + 1), step)
    if starts[-1] + block > n:
        starts = starts[starts + block <= n]
    if starts.size == 0:
        starts = np.array([0])
        block = n
    if block <= 0:
        return -np.inf
    energies = (cs[starts + block] - cs[starts]) / block  # (blocks, ch)
    loud = -0.691 + 10 * np.log10(np.maximum(energies.sum(axis=1), 1e-12))
    loud = loud[np.isfinite(loud)]
    if loud.size == 0:
        return -np.inf
    gated = loud[loud > ABS_GATE]
    if gated.size == 0:
        return -np.inf
    rel = -0.691 + 10 * np.log10(np.mean(10 ** ((gated + 0.691) / 10))) + REL_GATE
    gated2 = gated[gated > rel]
    if gated2.size == 0:
        return float(gated.mean())
    return float(-0.691 + 10 * np.log10(np.mean(10 ** ((gated2 + 0.691) / 10))))


def gain_for(lufs: float, target_lufs: float, max_gain_db: float = 24.0) -> float:
    """把 lufs 的素材拉到 target_lufs 所需的线性增益（带上限）。"""
    if not np.isfinite(lufs):
        return 1.0
    db = target_lufs - lufs
    db = max(-60.0, min(max_gain_db, db))
    return float(10 ** (db / 20.0))


def peak_dbfs(data) -> float:
    if isinstance(data, (bytes, bytearray)):
        data = np.frombuffer(data, dtype=np.float32)
    arr = np.asarray(data, dtype=np.float32)
    if arr.size == 0:
        return -np.inf
    p = float(np.max(np.abs(arr)))
    return 20 * math.log10(p) if p > 0 else -np.inf
