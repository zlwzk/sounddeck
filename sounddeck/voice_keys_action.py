"""语音按键动作注入：解析后的动作 → 键盘 / 鼠标模拟。

底层走 SendInput 风格的系统按键库（与 SD 现有热键同一套依赖），不读写游戏内存、不挂钩游戏进程。
已落地：组合键 `key`、鼠标点击 `mouse`、长按 `hold`、连发 `repeat`、滚轮 `wheel`、宏序列 `macro`。
横向滚轮（left/right）底层库暂未暴露独立接口，记录不触达。

注入可替换：传入 `simulator`（带 `.record(kind, payload)`）时只记录不触达真实设备，便于单测。
"""

from __future__ import annotations

import time
from typing import Any, Optional

from . import logs
from .voice_keys_model import validate_action

_MOUSE_MAP = {"left": "left", "right": "right", "middle": "middle", "x1": "x1", "x2": "x2"}


class ActionInjector:
    """按动作类型执行注入；默认真实注入，可注入替身做测试。"""

    def __init__(self, simulator: Optional[Any] = None) -> None:
        self.simulator = simulator  # 测试替身：record(kind, payload)

    def run(self, action: dict) -> dict:
        ok, reason = validate_action(action)
        if not ok:
            return {"ok": False, "reason": reason, "action": action}

        atype = action.get("type")
        try:
            if atype == "key":
                self._inject_key(action.get("keys") or [])
            elif atype == "mouse":
                self._inject_mouse(action.get("button"))
            elif atype == "hold":
                self._inject_hold(action.get("keys") or [], action.get("holdMs") or 0)
            elif atype == "repeat":
                rep = action.get("repeat") or {}
                self._inject_repeat(
                    action.get("keys") or [],
                    int(rep.get("times") or 1),
                    int(rep.get("intervalMs") or 120),
                )
            elif atype == "wheel":
                self._inject_wheel(action.get("wheel") or "down")
            elif atype == "macro":
                self._inject_macro(action.get("macro") or [])
            else:
                return {"ok": False, "reason": f"未知动作类型：{atype}", "action": action}
            return {"ok": True, "reason": "", "action": action}
        except Exception as exc:  # 注入失败不得拖垮语音线程
            logs.error("语音按键注入失败", exc)
            return {"ok": False, "reason": f"{type(exc).__name__}: {exc}", "action": action}

    # ---------- 真实注入 ----------

    def _record(self, kind: str, payload: dict) -> None:
        if self.simulator is not None:
            self.simulator.record(kind, payload)

    def _press_all(self, keys: list[str]) -> None:
        import keyboard

        for k in keys:
            keyboard.press(k)

    def _release_all(self, keys: list[str]) -> None:
        import keyboard

        for k in reversed(keys):
            keyboard.release(k)

    def _tap_keys(self, keys: list[str]) -> None:
        """点按一次组合键：按下全部 → 短暂保持 → 反向松开。"""
        self._press_all(keys)
        try:
            time.sleep(0.02)
        finally:
            self._release_all(keys)

    def _inject_key(self, keys: list[str]) -> None:
        if self.simulator is not None:
            self._record("key", {"keys": keys})
            return
        self._tap_keys(keys)

    def _inject_hold(self, keys: list[str], hold_ms: int) -> None:
        if self.simulator is not None:
            self._record("hold", {"keys": keys, "holdMs": hold_ms})
            return
        self._press_all(keys)
        try:
            time.sleep(max(hold_ms, 0) / 1000)
        finally:
            self._release_all(keys)

    def _inject_repeat(self, keys: list[str], times: int, interval_ms: int) -> None:
        if self.simulator is not None:
            self._record("repeat", {"keys": keys, "times": times, "intervalMs": interval_ms})
            return
        for i in range(max(times, 1)):
            self._tap_keys(keys)
            if i < max(times, 1) - 1:
                time.sleep(max(interval_ms, 20) / 1000)

    def _inject_wheel(self, direction: str) -> None:
        if direction in ("left", "right"):
            # 横向滚轮当前底层库未暴露独立接口，先记录不触达，避免误滚
            self._record("wheel", {"wheel": direction, "supported": False})
            logs.info("语音按键横向滚轮暂不支持：%s", direction)
            return
        delta = 1 if direction == "up" else -1
        if self.simulator is not None:
            self._record("wheel", {"wheel": direction, "delta": delta})
            return
        import mouse

        mouse.wheel(delta)

    def _inject_macro(self, steps: list[dict]) -> None:
        if self.simulator is not None:
            self._record("macro", {"steps": steps})
            return
        for st in steps:
            keys = st.get("keys") or []
            hold_ms = int(st.get("holdMs") or 0)
            gap_ms = int(st.get("gapMs") or 0)
            self._inject_hold(keys, hold_ms)
            if gap_ms:
                time.sleep(gap_ms / 1000)

    def _inject_mouse(self, button: str) -> None:
        btn = _MOUSE_MAP.get(button, "left")
        if self.simulator is not None:
            self._record("mouse", {"button": btn})
            return
        import mouse

        mouse.click(btn)


def run_action(action: dict, simulator: Optional[Any] = None) -> dict:
    """便捷入口：一次性执行。"""
    return ActionInjector(simulator).run(action)
