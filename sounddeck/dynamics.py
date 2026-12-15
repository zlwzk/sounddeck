"""总线动态保护：轻量向下压缩 + 峰值砖顶，防止音频突然变响 / 削波爆音。

设计原则（保音质优先）：
- 低于阈值的信号原样通过，不对正常电平做染色；
- 仅对持续偏响的段落做温和衰减（低压缩比、快攻慢放），尽量保留瞬态细节；
- 最后一道峰值砖顶，挡住超过 ceiling 的样本，避免数字削波成爆音。

本模块只做纯信号处理，不接触设备 / 线程锁，便于离线单测。
"""
from __future__ import annotations

import numpy as np


class DynamicsGuard:
    """帧级动态保护。每个输出端点持有一个实例，回调线程内逐帧调用。"""

    def __init__(
        self,
        sample_rate: int = 48000,
        threshold_rms: float = 0.30,
        ratio: float = 2.5,
        ceiling: float = 0.95,
        attack_ms: float = 5.0,
        release_ms: float = 160.0,
    ) -> None:
        self.sr = max(1, int(sample_rate))
        self.threshold = float(threshold_rms)
        self.ratio = float(ratio)
        self.ceiling = float(ceiling)
        self._attack = self._coeff(attack_ms)
        self._release = self._coeff(release_ms)
        self._gain = 1.0

    def _coeff(self, ms: float) -> float:
        """一阶平滑系数：ms 为时间常数（毫秒）。"""
        tau = ms / 1000.0
        if tau <= 0:
            return 1.0
        return float(1.0 - np.exp(-1.0 / (self.sr * tau)))

    def process(self, arr: np.ndarray) -> np.ndarray:
        """就地处理一帧交错 float32 PCM，返回同一数组。"""
        if arr is None or arr.size == 0:
            return arr
        # 坏样本先清零，避免 NaN/Inf 送设备变成电流杂音
        if not np.all(np.isfinite(arr)):
            arr[~np.isfinite(arr)] = 0.0

        rms = float(np.sqrt(np.mean(arr * arr))) if arr.size else 0.0
        # 超过阈值才计算压缩目标增益；阈值以下保持原样
        if rms > self.threshold:
            in_db = 20.0 * np.log10(max(rms, 1e-12))
            thr_db = 20.0 * np.log10(max(self.threshold, 1e-12))
            gr_db = (in_db - thr_db) * (1.0 - 1.0 / self.ratio)
            target = float(10.0 ** (-gr_db / 20.0))
        else:
            target = 1.0

        # 快攻（压下去）慢放（抬回来），避免音量硬跳产生咔哒声
        coeff = self._attack if target < self._gain else self._release
        self._gain += coeff * (target - self._gain)
        if self._gain > 1.0:
            self._gain = 1.0
        arr *= self._gain

        # 峰值砖顶：任何样本都不超过 ceiling，杜绝削波
        pk = float(np.max(np.abs(arr))) if arr.size else 0.0
        if pk > self.ceiling and pk > 0:
            arr *= self.ceiling / pk
        return arr
