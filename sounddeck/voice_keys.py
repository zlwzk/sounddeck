"""语音按键引擎（VoiceKeys）：复用现有语音识别文本，旁路匹配独立规则并注入按键。

与声音触发词完全隔离：
- 声音触发 → 播放音效（既有 voice.py 路径，不动）
- 语音按键 → 按独立 Profile 规则注入键盘/鼠标（本模块）

总开关默认关闭，手动开启；开启后才启动进程监控线程。
"""

from __future__ import annotations

import time
from typing import Optional

from . import logs
from .voice_keys_action import ActionInjector
from .voice_keys_model import norm_text, rule_valid
from .voice_keys_store import VoiceKeysStore
from .voice_keys_watch import ProcessWatcher


class VoiceKeys:
    def __init__(self, app) -> None:
        self.app = app
        self.store = VoiceKeysStore(app.lib.data_dir)
        self.injector = ActionInjector()
        self.watcher = ProcessWatcher(
            profiles_getter=self.store.list_profiles,
            settings_getter=self.store.load_settings,
            on_match=self._on_match,
        )
        self.last_text = ""
        self.last_hit: dict = {}
        self._last_fire: dict[str, float] = {}
        self._matched: Optional[dict] = None
        self._current_process = ""

    # ---------- 开关 / 配置 ----------

    def settings(self) -> dict:
        return self.store.load_settings()

    def enabled(self) -> bool:
        return bool(self.settings().get("enabled"))

    def set_enabled(self, on: bool) -> dict:
        self.store.save_settings({"enabled": bool(on)})
        if on:
            self.watcher.start()
        else:
            self.watcher.stop()
        return self.state()

    def apply(self) -> None:
        """按持久化状态启停监控线程（启动时调用）。"""
        if self.enabled():
            self.watcher.start()
        else:
            self.watcher.stop()

    def restart(self) -> None:
        self.watcher.stop()
        self.apply()

    # ---------- 规则匹配（被 voice.py 分流调用） ----------

    def on_text(self, text: str) -> None:
        if not self.enabled():
            return
        self.last_text = text or ""
        profile = self.watcher.current_profile() or self._default_profile()
        if not profile:
            return
        settings = self.settings()
        cooldown = float(settings.get("cooldown", 2.0) or 2.0)
        now = time.time()
        text_norm = norm_text(text)

        for rule in profile.get("rules") or []:
            if not rule_valid(rule):
                continue
            if now - self._last_fire.get(rule["id"], 0) < cooldown:
                continue
            if any(norm_text(ph) and norm_text(ph) in text_norm for ph in rule.get("phrases") or []):
                self._last_fire[rule["id"]] = now
                res = self.injector.run(rule.get("action") or {})
                hit = {
                    "ruleId": rule["id"],
                    "phrases": rule.get("phrases") or [],
                    "profile": profile.get("name") or "",
                    "action": rule.get("action") or {},
                    "ok": bool(res.get("ok")),
                    "reason": res.get("reason", ""),
                }
                self.last_hit = hit
                logs.info("语音按键命中 [%s] %s -> %s", profile.get("name"), rule.get("phrases"), res.get("ok"))
                self._emit({"text": self.last_text, "hit": hit, "status": "listening"})
                break

    def _default_profile(self) -> Optional[dict]:
        default_id = self.settings().get("defaultProfile") or ""
        if not default_id:
            return None
        return self.store.get_profile(default_id)

    # ---------- Profile CRUD 代理 ----------

    def list_profiles(self) -> list[dict]:
        return self.store.list_profiles()

    def get_profile(self, pid: str) -> Optional[dict]:
        return self.store.get_profile(pid)

    def save_profile(self, profile: dict) -> dict:
        return self.store.save_profile(profile)

    def delete_profile(self, pid: str) -> bool:
        return self.store.delete_profile(pid)

    # ---------- 事件 ----------

    def _on_match(self, profile: Optional[dict], process: str) -> None:
        self._matched = profile
        self._current_process = process or ""
        self._emit({"matched": bool(profile), "profile": (profile or {}).get("name", ""), "process": self._current_process})

    def _emit(self, data: dict) -> None:
        try:
            self.app._broadcast("voice_keys", data)
        except Exception:
            pass

    def state(self) -> dict:
        profiles = self.store.list_profiles()
        return {
            "enabled": self.enabled(),
            "cooldown": float(self.settings().get("cooldown", 2.0) or 2.0),
            "currentProcess": self._current_process,
            "matchedProfile": (self._matched or {}).get("id", ""),
            "matchedProfileName": (self._matched or {}).get("name", ""),
            "lastText": self.last_text,
            "lastHit": self.last_hit,
            "profiles": [{"id": p["id"], "name": p["name"], "processes": p.get("processes") or [], "rules": len(p.get("rules") or [])} for p in profiles],
        }
