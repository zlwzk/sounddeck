"""麦克风电平表：常驻采集输入电平，供设置页「麦克风测试」做响度对照。

只测量、不播放、不回环（避免啸叫）：打开后持续读输入流峰值 / RMS，
前端轮询读取，与参考播放音的输出电平并排展示，方便用户判断自己说话
与播放出去的音效两路响度是否平衡。
"""
from __future__ import annotations

import threading
from typing import Optional


def _resolve_device_index(device_name: Optional[str]) -> Optional[int]:
    """按设备名匹配 sounddevice 输入设备索引；空名返回 None（用系统默认）。"""
    if not device_name:
        return None
    try:
        import sounddevice as sd

        for i, d in enumerate(sd.query_devices()):
            if d.get("max_input_channels", 0) > 0 and d.get("name") == device_name:
                return i
    except Exception:
        pass
    return None


class MicLevelMeter:
    """单输入设备电平表。start/stop 幂等，回调线程内只更新标量电平。"""

    def __init__(self) -> None:
        self._stream = None
        self._lock = threading.Lock()
        self.active = False
        self.peak = 0.0
        self.rms = 0.0
        self.error = ""

    def _callback(self, indata, frames, time_info, status) -> None:  # noqa: ANN001
        try:
            import numpy as np

            mono = indata[:, 0] if getattr(indata, "ndim", 1) > 1 else indata
            if mono.size:
                self.peak = float(np.max(np.abs(mono)))
                self.rms = float(np.sqrt(np.mean(mono * mono)))
        except Exception:
            pass

    def start(self, device_name: Optional[str] = None) -> dict:
        """启动电平采集；重复调用会先释放旧流。返回状态字典。"""
        self.stop()
        try:
            import sounddevice as sd

            dev = _resolve_device_index(device_name)
            self._stream = sd.InputStream(
                samplerate=48000,
                channels=1,
                dtype="int16",
                blocksize=1024,
                device=dev,
                callback=self._callback,
            )
            self._stream.start()
            self.active = True
            self.error = ""
        except Exception as exc:  # noqa: BLE001
            self.active = False
            self.error = f"{type(exc).__name__}: {exc}"
        return self.status()

    def stop(self) -> None:
        self.active = False
        self.peak = 0.0
        self.rms = 0.0
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def status(self) -> dict:
        return {
            "active": self.active,
            "peak": round(self.peak, 3),
            "rms": round(self.rms, 3),
            "error": self.error,
        }
