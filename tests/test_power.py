"""防睡眠模块（KeepAwake）生命周期单测：启停幂等、退出释放。"""
from __future__ import annotations

from sounddeck.power import KeepAwake


def test_start_stop_no_raise():
    k = KeepAwake()
    k.start()
    k.start()  # 重复启动不抛异常
    k.stop()
    k.stop()  # 重复停止不抛异常


def test_stop_clears_thread():
    k = KeepAwake()
    k.start()
    k.stop()
    assert k._thread is None
