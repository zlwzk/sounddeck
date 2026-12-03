"""验证常驻 STA 对话框线程：WinForms 预热一次，之后调用即时（无 GUI 交互）。"""
import sys, time
sys.path.insert(0, r"E:\DoubaoProjects\sounddeck")
from sounddeck.app import _DialogWorker

w = _DialogWorker.instance()
t0 = time.time()
r = w.call(lambda: 42, timeout=20)
warm = time.time() - t0
print(f"worker result={r} warmup={warm:.2f}s err={w._err}")
assert r == 42, r
t0 = time.time()
r2 = w.call(lambda: "ok", timeout=5)
second = time.time() - t0
print(f"second call={second:.3f}s result={r2}")
assert r2 == "ok"
assert second < 1.0, f"second call too slow: {second}"
print("PASS dialog worker (STA + WinForms warm, instant reuse)")