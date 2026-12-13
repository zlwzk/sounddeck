"""语音按键（VoiceKeys）数据模型：Profile / 规则 / 动作的清洗、校验与归一化。

纯数据层，不做注入、不开线程；便于单测与后续替换。
配置与声音库完全隔离：这里只描述「说什么 → 按什么」。
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Any, Optional

# ---------- 动作类型 ----------
ACTION_TYPES = ("key", "mouse", "hold", "repeat", "wheel", "macro")
MOUSE_BUTTONS = ("left", "right", "middle", "x1", "x2")
WHEEL_DIRS = ("up", "down", "left", "right")
MODIFIERS = ("ctrl", "alt", "shift", "win")

_PUNCT = re.compile(r"[\s，。！？、,.!?；;：:]+")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def norm_text(s: Any) -> str:
    """触发文本归一：去标点空白、小写。与声音触发词口径保持一致。"""
    return _PUNCT.sub("", str(s or "")).lower()


def normalize_process(name: Any) -> str:
    """进程名归一：小写、去掉结尾 `.exe`。

    不能用 ``rstrip(".exe")``——它按字符集裁剪，会把结尾的 e 也啃掉，
    导致同一进程在存取两侧算出不同名字、反复新建重复配置。
    """
    key = str(name or "").strip().lower()
    if key.endswith(".exe"):
        key = key[:-4]
    return key.strip()


# ---------- 动作清洗 / 校验 ----------

def _clean_keys(raw: Any) -> list[str]:
    if not isinstance(raw, (list, tuple)):
        return []
    out: list[str] = []
    for k in raw:
        ks = str(k or "").strip().lower()
        if ks and ks not in out:
            out.append(ks)
    return out


def clean_action(raw: Any) -> dict:
    """把前端传来的动作字典清洗成稳定结构；缺省字段补齐，未知字段保留。"""
    a = dict(raw) if isinstance(raw, dict) else {}
    atype = str(a.get("type") or "key").lower()
    if atype not in ACTION_TYPES:
        atype = "key"
    a["type"] = atype
    a.setdefault("keys", _clean_keys(a.get("keys")))
    a.setdefault("button", "left")
    a.setdefault("wheel", "down")
    a.setdefault("holdMs", int(a.get("holdMs") or 0))
    a.setdefault("repeat", {"times": int((a.get("repeat") or {}).get("times") or 1), "intervalMs": int((a.get("repeat") or {}).get("intervalMs") or 120)})
    a.setdefault("macro", [])
    return a


def validate_action(action: dict) -> tuple[bool, str]:
    """校验动作是否可执行。返回 (是否通过, 拒绝原因)。"""
    atype = action.get("type")
    if atype not in ACTION_TYPES:
        return False, f"未知动作类型：{atype}"

    if atype in ("key", "hold", "repeat"):
        keys = action.get("keys") or []
        if not keys:
            return False, "按键不能为空"
        for k in keys:
            if k in MODIFIERS:
                continue
            if len(k) == 1 or k.startswith("f") or k in {"space", "enter", "tab", "esc", "escape", "backspace", "delete", "home", "end", "up", "down", "left", "right", "insert", "page up", "page down", "caps lock", "shift", "ctrl", "alt"}:
                continue
            return False, f"无法识别的按键：{k}"

    if atype == "mouse":
        if action.get("button") not in MOUSE_BUTTONS:
            return False, f"未知鼠标键：{action.get('button')}"

    if atype == "wheel":
        if action.get("wheel") not in WHEEL_DIRS:
            return False, f"未知滚轮方向：{action.get('wheel')}"

    if atype == "macro":
        steps = action.get("macro") or []
        if not steps:
            return False, "宏序列不能为空"
        for st in steps:
            if not isinstance(st, dict) or not (st.get("keys") or []):
                return False, "宏步骤缺少按键"
    return True, ""


def clean_rule(raw: Any) -> dict:
    """清洗单条语音规则。"""
    r = dict(raw) if isinstance(raw, dict) else {}
    r["id"] = str(r.get("id") or new_id())
    phrases = r.get("phrases")
    if isinstance(phrases, str):
        phrases = [x for x in phrases.replace("，", ",").split(",")]
    if not isinstance(phrases, list):
        phrases = []
    clean_phrases: list[str] = []
    for p in phrases:
        ps = str(p or "").strip()
        if ps and ps not in clean_phrases:
            clean_phrases.append(ps)
    r["phrases"] = clean_phrases
    r["enabled"] = bool(r.get("enabled", True))
    r["action"] = clean_action(r.get("action"))
    r["note"] = str(r.get("note") or "")
    return r


def rule_valid(rule: dict) -> bool:
    """规则可参与匹配：有短语、动作合法且启用。"""
    if not rule.get("enabled", True):
        return False
    if not rule.get("phrases"):
        return False
    ok, _ = validate_action(rule.get("action") or {})
    return ok


def clean_profile(raw: Any) -> dict:
    """清洗单个游戏 Profile；进程名归一化，规则逐条清洗。"""
    p = dict(raw) if isinstance(raw, dict) else {}
    p["id"] = str(p.get("id") or new_id())
    p["name"] = str(p.get("name") or "新游戏配置")
    p["processes"] = [normalize_process(x) for x in (p.get("processes") or []) if normalize_process(x)]
    p["blacklist"] = [normalize_process(x) for x in (p.get("blacklist") or []) if normalize_process(x)]
    rules = [clean_rule(x) for x in (p.get("rules") or [])]
    p["rules"] = rules
    p["updatedAt"] = str(p.get("updatedAt") or time.strftime("%Y-%m-%d %H:%M:%S"))
    return p


def profile_valid(p: dict) -> bool:
    return bool(p.get("name")) and isinstance(p.get("rules"), list)
