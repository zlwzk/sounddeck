"""外部适配器框架：BaseAdapter + 注册表 + 内置占位驱动。"""

from . import stubs  # noqa: F401  导入即完成占位驱动注册
from .base import (
    BaseAdapter,
    available,
    get_adapter,
    register,
)

__all__ = ["BaseAdapter", "available", "get_adapter", "register"]
