"""统一日志：滚动写入 %APPDATA%\\SoundDeck\\logs\\app.log，供排查「按钮没反应 / 路径不对」等问题。
记录内容：启动信息、API 请求（方法 / 路径 / 状态 / 耗时 / 异常栈）、文件选择器返回值、扫描 / 删除 / 替换等关键操作、前端上报的错误。"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
import time
from pathlib import Path

LOG_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "SoundDeck" / "logs"
LOG_PATH = LOG_DIR / "app.log"
_logger: logging.Logger | None = None


def get() -> logging.Logger:
    global _logger
    if _logger is None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        lg = logging.getLogger("sounddeck")
        lg.setLevel(logging.INFO)
        lg.propagate = False
        h = logging.handlers.RotatingFileHandler(LOG_PATH, maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S"))
        lg.addHandler(h)
        _logger = lg
    return _logger


def info(msg: str, *a) -> None:
    get().info(msg, *a)


def warn(msg: str, *a) -> None:
    get().warning(msg, *a)


def error(msg: str, exc: BaseException | None = None) -> None:
    if exc is not None:
        get().error("%s: %s: %s", msg, type(exc).__name__, exc, exc_info=exc)
    else:
        get().error(msg)


def ui(level: str, message: str, stack: str = "", extra: dict | None = None) -> None:
    """前端上报的 console 错误 / 未处理异常。"""
    line = f"[UI] {message}"
    if extra:
        line += " " + json.dumps(extra, ensure_ascii=False)[:500]
    if stack:
        line += "\n    " + stack.replace("\n", "\n    ")[:2000]
    (get().error if level in ("error", "unhandledrejection") else get().warning)(line)


def tail(n: int = 200) -> list[str]:
    if not LOG_PATH.exists():
        return []
    try:
        with open(LOG_PATH, "r", encoding="utf-8", errors="replace") as f:
            return f.readlines()[-n:]
    except Exception:
        return []


def startup_banner(version: str, port: int) -> None:
    get().info("==== SoundDeck %s 启动  python %s  port=%s  data=%s ====", version, sys.version.split()[0], port, LOG_DIR.parent)
