"""总线动态保护（DynamicsGuard）单测：小信号不染色、大信号封顶、坏样本安全。"""
from __future__ import annotations

import numpy as np

from sounddeck.dynamics import DynamicsGuard


def _frame(n: int, peak: float, sr: int = 48000) -> np.ndarray:
    t = np.arange(n) / sr
    return (peak * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def test_quiet_signal_passes_through_untouched():
    g = DynamicsGuard()
    arr = _frame(4800, 0.12)  # 低电平，远低于阈值
    out = g.process(arr.copy())
    # 阈值以下不衰减，增益保持 1
    assert g._gain == 1.0
    assert np.allclose(out, arr, atol=1e-6)


def test_loud_signal_is_capped_at_ceiling():
    g = DynamicsGuard(ceiling=0.95)
    arr = _frame(4800, 1.6)  # 超出满幅
    out = g.process(arr.copy())
    assert float(np.max(np.abs(out))) <= 0.95 + 1e-6


def test_guard_reduces_gain_on_sustained_loud_signal():
    g = DynamicsGuard(threshold_rms=0.30, ratio=2.5)
    # 多帧持续大信号，增益包络应被压下来
    for _ in range(20):
        g.process(_frame(4800, 0.9).copy())
    assert g._gain < 1.0


def test_nan_inf_are_zeroed_without_crash():
    g = DynamicsGuard()
    arr = np.array([0.5, np.nan, 0.3, np.inf, -0.2, -np.inf], dtype=np.float32)
    out = g.process(arr.copy())
    assert np.all(np.isfinite(out))
    assert float(np.max(np.abs(out))) <= 0.95 + 1e-6


def test_silence_does_not_raise():
    g = DynamicsGuard()
    out = g.process(np.zeros(4800, dtype=np.float32))
    assert np.allclose(out, 0.0)
    assert g._gain == 1.0


def test_empty_frame_is_safe():
    g = DynamicsGuard()
    assert g.process(np.array([], dtype=np.float32)).size == 0
