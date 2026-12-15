"""麦克风电平表（MicLevelMeter）纯逻辑单测：电平计算与状态复位，不真实打开音频流。"""
from __future__ import annotations

import numpy as np

from sounddeck.mic_meter import MicLevelMeter


def test_initial_status_idle():
    m = MicLevelMeter()
    st = m.status()
    assert st["active"] is False
    assert st["peak"] == 0.0
    assert st["rms"] == 0.0
    assert st["error"] == ""


def test_callback_updates_peak_and_rms():
    m = MicLevelMeter()
    data = np.array([[0.2], [0.5], [-0.3]], dtype=np.float32)
    m._callback(data, 3, None, None)
    st = m.status()
    assert st["peak"] == 0.5
    assert st["rms"] > 0.0


def test_stop_resets_levels():
    m = MicLevelMeter()
    data = np.array([[0.8], [-0.8]], dtype=np.float32)
    m._callback(data, 2, None, None)
    m.stop()
    st = m.status()
    assert st["active"] is False
    assert st["peak"] == 0.0
    assert st["rms"] == 0.0
