"""远期外部设备 / 服务适配器骨架。

设计思路（与 CompanionDeck 的能力门控一致）：

- 每种外部目标（OBS 场景、Spotify 播放控制、外部混音台等）实现一个
  :class:`BaseAdapter` 子类，在 ``capabilities`` 里声明自己支持哪些动作；
- 引擎 / 服务层通过 ``supports(cap)`` 判断能不能调用，未实现的动作由
  :meth:`require` 抛 ``NotImplementedError``，而不是静默失败；
- 用 :func:`register` 登记后，:func:`get_adapter` 按名称取出实例。

v1.6.0 仅提供框架与占位驱动，不包含 OBS / Spotify 的真实连接实现。
"""

from __future__ import annotations

from abc import ABC
from typing import Any


class BaseAdapter(ABC):
    """所有外部适配器的基类。子类覆写需要支持的动作即可。"""

    name: str = "base"
    #: 能力集合，例如 ``{"play", "stop", "next", "scene_switch", "media_control"}``
    capabilities: set[str] = set()

    def __init__(self, config: dict[str, Any] | None = None) -> None:
        self.config = config or {}

    # ---- 能力门控 ----
    def supports(self, capability: str) -> bool:
        return capability in self.capabilities

    def require(self, capability: str) -> None:
        if not self.supports(capability):
            raise NotImplementedError(f"适配器 {self.name} 不支持能力：{capability}")

    # ---- 通用媒体控制（子类按需覆写） ----
    def play(self, payload: dict[str, Any] | None = None) -> None:
        self.require("play")

    def stop(self, payload: dict[str, Any] | None = None) -> None:
        self.require("stop")

    def next(self, payload: dict[str, Any] | None = None) -> None:
        self.require("next")

    def action(self, capability: str, payload: dict[str, Any] | None = None) -> Any:
        """通用动作入口；子类可覆写做统一分发。"""
        self.require(capability)
        return None


_REGISTRY: dict[str, type[BaseAdapter]] = {}


def register(cls: type[BaseAdapter]) -> type[BaseAdapter]:
    """类装饰器：把适配器登记进注册表。"""
    _REGISTRY[cls.name] = cls
    return cls


def get_adapter(name: str, config: dict[str, Any] | None = None) -> BaseAdapter | None:
    cls = _REGISTRY.get(name)
    return cls(config) if cls else None


def available() -> list[str]:
    """已登记适配器名称列表。"""
    return sorted(_REGISTRY)
