"""验证常驻 STA 对话框线程：WinForms 预热一次，之后调用即时（无 GUI 交互）。"""
from __future__ import annotations

import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="WinForms STA 线程仅 Windows")


def test_dialog_worker_sta_warm_reuse():
    from sounddeck.app import _DialogWorker

    w = _DialogWorker.instance()
    t0 = time.time()
    r = w.call(lambda: 42, timeout=20)
    assert r == 42

    t0 = time.time()
    r2 = w.call(lambda: "ok", timeout=5)
    second = time.time() - t0
    assert r2 == "ok"
    assert second < 1.0, f"second call too slow: {second}"
