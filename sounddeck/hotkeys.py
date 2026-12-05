"""全局热键：普通组合键、鼠标键、小键盘 Alt+数字码 / 索引热键、特殊热键。"""

from __future__ import annotations

import threading
import time
from typing import Callable, Optional

import keyboard
import mouse

from .library import hotkey_key, hotkey_label

SPECIAL_ACTIONS = {
    "stop": "停止播放",
    "play_pause": "暂停/继续",
    "play_selected": "播放选中",
    "prev": "上一首",
    "next": "下一首",
    "random": "随机播放",
    "random_all": "全库随机",
    "prev_category": "上一个分类",
    "next_category": "下一个分类",
    "start_recording": "开始录音",
    "stop_recording": "停止录音",
    "jump_back": "后退 N 秒",
    "jump_forward": "前进 N 秒",
    "volume_down": "扬声器音量 -",
    "volume_up": "扬声器音量 +",
    "mute": "静音扬声器",
    "mic_mute": "静音麦克风输出",
    "mode_default": "播放模式：双路",
    "mode_speakers": "播放模式：扬声器",
    "mode_mic": "播放模式：麦克风",
    "mode_next": "切换播放模式",
    "toggle_autokeys": "开关 Auto Keys",
    "toggle_hotkeys": "开关热键",
    "repeat": "开关单曲循环",
    "continue": "开关连播",
    "stop_all": "全部停止（含队列/任务流）",
    "overlay": "显示/隐藏悬浮窗",
    "queue_selected": "选中声音加入队列",
}


# ---------- 快捷键黑名单：避开系统快捷键、窗口控制键与游戏常用操作键 ----------
# 无修饰时禁止绑定的系统 / 窗口控制 / 游戏导航键
FORBIDDEN_BARE_KEYS = {
    "esc", "tab", "f10", "f12", "print screen", "pause",
    "delete", "backspace", "up", "down", "left", "right",
    "home", "end", "insert", "page up", "page down", "space",
}
# 无修饰时禁止的游戏移动键（WASD）
FORBIDDEN_BARE_CHARS = set("wasd")


def validate_hotkey(hk: Optional[dict]) -> tuple[bool, str]:
    """校验热键是否允许绑定。返回 (是否通过, 拒绝原因)；通过时原因为空串。"""
    if not hk:
        return True, ""
    kind = hk.get("kind")
    mods = [m.lower() for m in (hk.get("mods") or []) if m]
    key = (hk.get("key") or "").lower()

    if kind == "numpad":
        return True, ""  # 小键盘数字码由修饰键统一触发，单独管理

    if kind == "mouse":
        if not mods:
            return False, "鼠标侧键 / 中键需搭配 Ctrl / Alt / Shift 修饰键，避免游戏误触"
        return True, ""

    if not key:
        return False, "未识别到按键"
    if "win" in mods:
        return False, "Win 组合属于系统快捷键，已禁止绑定"
    if key == "f4" and "alt" in mods:
        return False, "Alt+F4 是关闭窗口快捷键，已禁止绑定"

    if not mods:
        if key in FORBIDDEN_BARE_KEYS:
            return False, f"「{key}」是系统 / 游戏常用键，需搭配修饰键使用"
        if len(key) == 1 and key in FORBIDDEN_BARE_CHARS:
            return False, "WASD 是游戏移动键，需搭配修饰键使用"
    return True, ""


class HotkeyManager:
    """把库里的热键注册到系统；库变化时 rebuild()。"""

    def __init__(self, lib, engine, on_action: Callable[[str], None], on_state: Callable[[], None]) -> None:
        self.lib = lib
        self.engine = engine
        self.on_action = on_action
        self.on_state = on_state
        self._handles: list = []
        self._lock = threading.RLock()
        self._enabled = True
        self._numcode: dict[str, list[str]] = {}
        self._numcode_ts: dict[str, float] = {}
        self._mouse_hooks: list = []
        self._install_mouse_hook()

    # ---------- 开关 ----------
    @property
    def enabled(self) -> bool:
        return self._enabled and self.lib.settings.get("hotkeys_enabled", True)

    def set_enabled(self, v: bool) -> None:
        self._enabled = v
        self.lib.settings["hotkeys_enabled"] = v
        self.rebuild()
        self.on_state()

    def toggle(self) -> bool:
        self.set_enabled(not self.enabled)
        return self.enabled

    # ---------- 注册 ----------
    def rebuild(self) -> None:
        with self._lock:
            for h in self._handles:
                try:
                    keyboard.remove_hotkey(h)
                except Exception:
                    pass
            self._handles.clear()
            if not self.enabled:
                return
            suppress = not self.lib.settings.get("pass_hotkeys", False)
            # 热栏热键优先
            for h in self.lib.data["hotbar"]["hotkeys"]:
                hk = h.get("hotkey")
                if hk and hk.get("kind") != "numpad":
                    self._register(hk, lambda sid=h["soundId"]: self._play_id(sid), suppress)
            # 分类随机热键
            for c in self.lib.categories():
                hk = c.get("hotkey")
                if hk and hk.get("kind") != "numpad":
                    self._register(hk, lambda cid=c["id"]: self.engine.play_random(cid), suppress)
            # 声音热键（开启「所有分类共用行热键」时：热键代表"本分类第 N 行"，按下时播放当前分类的第 N 行）
            shared_rows = bool(self.lib.settings.get("same_hotkeys_all_categories"))
            for s in self.lib.data["sounds"]:
                hk = s.get("hotkey")
                if hk and hk.get("kind") != "numpad":
                    self._register(hk, (lambda sid=s["id"]: self._play_row(sid)) if shared_rows else (lambda sid=s["id"]: self._play_id(sid)), suppress)
            # 特殊热键
            for action, hk in (self.lib.settings.get("special_hotkeys") or {}).items():
                if hk and hk.get("kind") != "numpad":
                    self._register(hk, lambda a=action: self.on_action(a), suppress)

    def _register(self, hk: dict, cb, suppress: bool) -> None:
        combo = hotkey_to_combo(hk)
        if not combo:
            return
        try:
            self._handles.append(keyboard.add_hotkey(combo, cb, suppress=suppress, trigger_on_release=False))
        except Exception:
            pass

    def _play_id(self, sid: str) -> None:
        s = self.lib.sound(sid)
        if s:
            self.engine.play_sound(s, None, "hotkey")

    def _play_row(self, sid: str) -> None:
        """共用行热键：找到该声音在其分类中的行号，播放「当前选中分类」同一行的声音；无对应行则退回原声音。"""
        owner = self.lib.sound(sid)
        if not owner:
            return
        cur = self.lib.data.get("selected_category") or owner.get("categoryId")
        if cur == owner.get("categoryId"):
            self._play_id(sid)
            return
        src = [s for s in self.lib.data["sounds"] if s.get("categoryId") == owner.get("categoryId") and not s.get("hidden")]
        try:
            row = next(i for i, s in enumerate(src) if s["id"] == sid)
        except StopIteration:
            self._play_id(sid)
            return
        dst = [s for s in self.lib.data["sounds"] if s.get("categoryId") == cur and not s.get("hidden")]
        if row < len(dst):
            self._play_id(dst[row]["id"])  # 当前分类没有这一行：不播放（与 Soundpad 行为一致）

    # ---------- 鼠标热键 ----------
    def _install_mouse_hook(self) -> None:
        def cb(x, y, button, pressed) -> None:
            if not pressed or not self.enabled:
                return
            key = {"x1": "4", "x2": "5", "middle": "3"}.get(button)
            if not key:
                return
            mods = current_mods()
            if not mods and key != "middle":
                return  # 无修饰键的侧键不拦截，避免误触
            hk = {"kind": "mouse", "key": key, "mods": mods}
            k = hotkey_key(hk)
            for s in self.lib.data["sounds"]:
                if s.get("hotkey") and hotkey_key(s["hotkey"]) == k:
                    self._play_id(s["id"])
                    return
            for h in self.lib.data["hotbar"]["hotkeys"]:
                if h.get("hotkey") and hotkey_key(h["hotkey"]) == k:
                    self._play_id(h["soundId"])
                    return

        try:
            self._mouse_hooks.append(mouse.on_button(cb, types=("x1", "x2", "middle")))
        except Exception:
            pass

    # ---------- 小键盘数字码 ----------
    def install_numcode(self) -> None:
        """Alt(+数字) / 索引热键：按住修饰键输入数字，松开时触发。"""

        def hook(event):
            if not self.enabled or event.event_type not in ("down",):
                return
            name = (event.name or "").lower()
            if name.startswith("num "):
                digit = name.split(" ", 1)[1]
                if digit.isdigit():
                    mods = current_mods()
                    cfg = self.lib.settings.get("numpad", {})
                    idx_cfg = self.lib.settings.get("index_hotkeys", {})
                    if cfg.get("enabled", True) and _mods_match(mods, cfg.get("modifier", "alt")):
                        self._numcode.setdefault("code", []).append(digit)
                        self._numcode_ts["code"] = time.time()
                    if idx_cfg.get("enabled") and _mods_match(mods, idx_cfg.get("modifier", "ctrl+alt")):
                        self._numcode.setdefault("index", []).append(digit)
                        self._numcode_ts["index"] = time.time()
            elif name in ("alt", "ctrl", "shift", "left windows", "windows"):
                # 修饰键松开时结算
                self._flush_numcode()

        try:
            keyboard.hook(hook, suppress=False)
        except Exception:
            pass

    def _flush_numcode(self) -> None:
        now = time.time()
        for kind in ("code", "index"):
            digits = self._numcode.get(kind)
            if digits and now - self._numcode_ts.get(kind, 0) < 3:
                try:
                    n = int("".join(digits))
                except ValueError:
                    n = 0
                if kind == "code":
                    for s in self.lib.data["sounds"]:
                        hk = s.get("hotkey")
                        if hk and hk.get("kind") == "numpad" and int(hk.get("code") or 0) == n:
                            self._play_id(s["id"])
                            break
                    else:
                        for h in self.lib.data["hotbar"]["hotkeys"]:
                            hk = h.get("hotkey")
                            if hk and hk.get("kind") == "numpad" and int(hk.get("code") or 0) == n:
                                self._play_id(h["soundId"])
                                break
                elif n > 0:
                    self.engine.play_index(n)
            self._numcode[kind] = []

    def shutdown(self) -> None:
        for h in self._handles:
            try:
                keyboard.remove_hotkey(h)
            except Exception:
                pass

    # ---------- 冲突检测 ----------
    def conflicts(self) -> list[dict]:
        """收集所有已绑定热键，返回同一热键被多个对象占用的冲突列表。"""
        groups: dict[str, list[tuple[dict, dict]]] = {}

        def add(hk: dict, owner: dict) -> None:
            k = hotkey_key(hk)
            if not k:
                return
            groups.setdefault(k, []).append((owner, hk))

        for s in self.lib.data["sounds"]:
            if s.get("hotkey"):
                add(s["hotkey"], {"type": "声音", "id": s["id"], "name": s.get("title") or s["id"]})
        for h in self.lib.data["hotbar"]["hotkeys"]:
            if h.get("hotkey"):
                sid = h["soundId"]
                s = self.lib.sound(sid)
                add(h["hotkey"], {"type": "热栏", "id": sid, "name": (s or {}).get("title") or sid})
        for c in self.lib.categories():
            if c.get("hotkey"):
                add(c["hotkey"], {"type": "分类", "id": c["id"], "name": c.get("name") or c["id"]})
        for action, hk in (self.lib.settings.get("special_hotkeys") or {}).items():
            if hk:
                add(hk, {"type": "特殊动作", "id": action, "name": SPECIAL_ACTIONS.get(action, action)})

        out: list[dict] = []
        for k, entries in groups.items():
            if len(entries) > 1:
                out.append({
                    "key": k,
                    "label": hotkey_label(entries[0][1]),
                    "owners": [o for o, _ in entries],
                })
        out.sort(key=lambda x: x["label"])
        return out


def current_mods() -> list[str]:
    mods = []
    if keyboard.is_pressed("ctrl"):
        mods.append("ctrl")
    if keyboard.is_pressed("alt"):
        mods.append("alt")
    if keyboard.is_pressed("shift"):
        mods.append("shift")
    if keyboard.is_pressed("left windows") or keyboard.is_pressed("right windows"):
        mods.append("win")
    return mods


def _mods_match(mods: list[str], spec: str) -> bool:
    want = sorted(x.strip() for x in (spec or "alt").lower().split("+") if x.strip())
    return sorted(mods) == want


def hotkey_to_combo(hk: dict) -> Optional[str]:
    if hk.get("kind") == "mouse":
        return None  # 鼠标热键由 mouse 库处理
    if hk.get("kind") == "numpad":
        return None
    parts = []
    for m in hk.get("mods") or []:
        m = m.lower()
        if m == "win":
            m = "left windows"
        parts.append(m)
    key = (hk.get("key") or "").lower()
    if not key:
        return None
    parts.append(key)
    return "+".join(parts)


def capture_next_hotkey(timeout: float = 10.0) -> dict:
    """阻塞等待用户按下组合键（用于“录制热键”）。Esc 取消。

    返回 ``{"hotkey": dict|None, "blocked": str}``；``blocked`` 记录最近一次被黑名单拒绝的原因。
    """
    result: dict = {}

    def _accept(hk: dict) -> None:
        ok, reason = validate_hotkey(hk)
        if ok:
            result["hotkey"] = hk
        else:
            result["blocked"] = reason  # 不结束录制，继续等待合法按键

    def hook(event):
        if event.event_type != "down":
            return
        name = event.name or ""
        if name == "esc":
            result["cancel"] = True
            return False
        mods = current_mods()
        if name in ("ctrl", "alt", "shift", "left windows", "right windows", "left ctrl", "right ctrl", "left alt", "right alt", "left shift", "right shift"):
            return
        if len(name) == 1 or name.startswith("f") or name in ("home", "end", "insert", "delete", "page up", "page down", "up", "down", "left", "right", "space", "tab", "print screen", "pause"):
            if name.startswith("num "):
                _accept({"kind": "key", "mods": mods, "key": name.replace("num ", "num")})
            else:
                _accept({"kind": "key", "mods": mods, "key": name})
            return False

    handle = keyboard.hook(hook, suppress=False)

    def on_mouse(x, y, button, pressed) -> None:
        if pressed:
            key = {"x1": "4", "x2": "5", "middle": "3"}.get(button)
            if key:
                _accept({"kind": "mouse", "mods": current_mods(), "key": key})

    mh = mouse.on_button(on_mouse, types=("x1", "x2", "middle"))
    t0 = time.time()
    while time.time() - t0 < timeout and "hotkey" not in result and not result.get("cancel"):
        time.sleep(0.02)
    keyboard.unhook(handle)
    mouse.unhook(mh)
    if result.get("cancel"):
        return {"hotkey": None, "blocked": ""}
    return {"hotkey": result.get("hotkey"), "blocked": result.get("blocked", "")}
