"""声音库：分类 / 声音条目 / 文件夹库 / 热栏 / 设置，JSON 持久化与自动备份。"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from pathlib import Path
from typing import Callable, Optional

AUDIO_EXTS = {".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma", ".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".ts", ".m2ts"}
NATIVE_EXTS = {".mp3", ".wav", ".flac", ".opus", ".m4a", ".aac"}  # BASS 直接解码；其余走 ffmpeg
VIDEO_EXTS = {".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".ts", ".m2ts"}
WF_STEP_TYPES = ("sound", "random", "stop_all", "mode", "volume", "delay")  # 任务流步骤类型


def _seg_sec(v) -> Optional[float]:
    """片段区间秒数归一：空值/非法值 → None；否则保留非负浮点。"""
    try:
        if v is None or v == "":
            return None
        f = float(v)
        return max(0.0, f) if f >= 0 else None
    except (TypeError, ValueError):
        return None

DEFAULT_SETTINGS: dict = {
    "play_mode": "both",  # both | speakers | mic
    "speaker_device": None,  # WASAPI 设备 id；None = 系统默认
    "mic_device": None,  # 虚拟麦克风设备 id；None = 自动识别 CABLE Input / VB-Audio
    "mic_devices": [],  # 额外的虚拟麦克风输出（多路），设备 id 列表
    "fade_in_ms": 0,
    "fade_out_ms": 150,
    "preview_volume": 0.35,
    "speaker_volume": 1.0,
    "mic_volume": 1.0,
    "mic_boost_db": 0.0,
    "normalization": {"enabled": True, "dynamic": True, "target_lufs": -23.0, "voice_lufs": None},
    "voice_activation_sound": {"enabled": False, "path": ""},
    "auto_stop_on_hotkey": True,
    "pass_hotkeys": False,
    "same_hotkeys_all_categories": False,
    "repeat": False,
    "continue_playback": False,
    "hotkeys_enabled": True,
    "numpad": {"enabled": True, "modifier": "alt"},
    "index_hotkeys": {"enabled": False, "modifier": "ctrl+alt"},
    "recorder": {"format": "m4a", "insert": "end", "normalize": True, "trim_silence": True, "max_seconds": 300, "dir": "", "source": "speakers", "mute_mic_while_recording": True},
    "autokeys": {"enabled": False, "rules": []},
    "remote": {"enabled": True, "port": 0, "token": ""},
    "autostart": False,
    "silent_start": True,
    "theme": "dark",
    "watch_folders": True,
    "density": "comfortable",
    "language": "zh",
    "tts": {"voice": "", "rate": 0, "pitch": 0, "volume": 100, "favVoices": []},
    "updates": {"check": True},
    "market": {"freesound_key": ""},
    "ui": {"show_hotbar": True, "hotbar_rows": 2, "columns": ["idx", "title", "wave", "duration", "hotkey", "playcount", "path"], "show_waveform": True, "wizard_done": False, "overlay_mode": "playing", "overlay_opacity": 0.92, "overlay_size": [320, 186]},
}


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def pinyin_full(text: str) -> str:
    """全拼（按键精灵 → anjianjingling）。"""
    try:
        from pypinyin import lazy_pinyin

        return "".join(lazy_pinyin(text, errors="default")).lower().replace(" ", "")
    except Exception:
        return ""


def search_py(text: str) -> str:
    """搜索用拼音串：首字母 + 空格 + 全拼，二者都可用 includes 匹配。"""
    return f"{pinyin_initials(text)} {pinyin_full(text)}".strip()


def pinyin_initials(text: str) -> str:
    """取拼音首字母（按键精灵 → ajjl）；中文以外的字符原样保留（小写）。"""
    try:
        from pypinyin import lazy_pinyin, Style
        parts = lazy_pinyin(text, style=Style.FIRST_LETTER, errors="default")
        return "".join(parts).lower().replace(" ", "")
    except Exception:
        return ""


def sanitize_filename(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", name).strip().strip(".")
    return name or "声音"


def fmt_duration(ms: Optional[float]) -> str:
    if ms is None:
        return "--:--"
    s = int(round(ms / 1000))
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    if h:
        return f"{h:d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"


class Library:
    """所有数据的持有者；线程不安全，由上层（引擎/服务）在锁内调用。"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.file = data_dir / "library.json"
        self.backup_dir = data_dir / "backups"
        self.backup_dir.mkdir(exist_ok=True)
        self.listeners: list[Callable[[str, dict], None]] = []
        self.data: dict = self._empty()
        self.load()

    # ---------- 持久化 ----------
    @staticmethod
    def _empty() -> dict:
        return {
            "version": 1,
            "categories": [{"id": "default", "name": "我的声音", "parentId": None, "icon": "home", "color": "#4f8cff", "hotkey": None}],
            "sounds": [],
            "folders": [],
            "hotbar": {"pages": [[]], "colors": {}, "hotkeys": [], "same_colors": True},
            "workflows": [],  # 任务流：[{id,name,steps:[{soundId,delayMs}],repeat}]
            "history": [],  # 播放历史：[{id, at}]
            "favGroups": [],  # 收藏夹分组：[{id,name,color,soundIds:[]}]
            "settings": json.loads(json.dumps(DEFAULT_SETTINGS)),
            "selected_category": "default",
        }

    def _merge_settings(self, saved: dict) -> dict:
        base = json.loads(json.dumps(DEFAULT_SETTINGS))
        for k, v in (saved or {}).items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k].update(v)
            else:
                base[k] = v
        return base

    def load(self) -> None:
        if self.file.exists():
            try:
                raw = json.loads(self.file.read_text(encoding="utf-8"))
                empty = self._empty()
                raw.setdefault("categories", empty["categories"])
                raw.setdefault("sounds", [])
                raw.setdefault("folders", [])
                raw.setdefault("hotbar", empty["hotbar"])
                raw.setdefault("workflows", [])
                raw.setdefault("history", [])
                # 兼容旧字段名（early beta 用 tags 表示列）
                ui = raw.get("settings", {}).get("ui") or {}
                # 旧版列配置迁移：index→idx，并默认显示波形列
                cols = ui.get("columns")
                if isinstance(cols, list):
                    cols = [("idx" if c == "index" else c) for c in cols]
                    if "wave" not in cols:
                        cols.insert(2, "wave")
                    ui["columns"] = cols
                if "hotbar_rows" in ui and isinstance(ui.get("hotbar_rows"), list):
                    ui["hotbar_rows"] = 2
                raw["settings"] = self._merge_settings(raw.get("settings", {}))
                self.data = raw
            except Exception:
                self._restore_backup() or self._backup("corrupt")
        self.save()

    def save(self, quiet: bool = False) -> None:
        tmp = self.file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.file)

    def _backup(self, tag: str = "") -> bool:
        try:
            name = f"library-{time.strftime('%Y%m%d')}{('-' + tag) if tag else ''}.json"
            dst = self.backup_dir / name
            if not dst.exists():
                dst.write_text(self.file.read_text(encoding="utf-8"), encoding="utf-8")
            return True
        except Exception:
            return False

    def _restore_backup(self) -> bool:
        try:
            backups = sorted(self.backup_dir.glob("library-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
            for b in backups:
                try:
                    raw = json.loads(b.read_text(encoding="utf-8"))
                    raw["settings"] = self._merge_settings(raw.get("settings", {}))
                    self.data = raw
                    return True
                except Exception:
                    continue
        except Exception:
            pass
        return False

    def daily_backup(self) -> None:
        if self.file.exists():
            self._backup()

    # ---------- 事件 ----------
    def emit(self, event: str, payload: Optional[dict] = None) -> None:
        for cb in list(self.listeners):
            try:
                cb(event, payload or {})
            except Exception:
                pass

    # ---------- 分类 ----------
    def categories(self) -> list[dict]:
        return self.data["categories"]

    def category(self, cid: str) -> Optional[dict]:
        return next((c for c in self.data["categories"] if c["id"] == cid), None)

    def add_category(self, name: str, parent_id: Optional[str] = None, color: Optional[str] = None, icon: str = "folder") -> dict:
        cat = {"id": new_id(), "name": name, "parentId": parent_id, "icon": icon, "color": color or "#4f8cff", "hotkey": None}
        self.data["categories"].append(cat)
        return cat

    def rename_category(self, cid: str, name: str) -> None:
        c = self.category(cid)
        if c:
            c["name"] = name

    def set_category_hotkey(self, cid: str, hotkey: Optional[dict]) -> None:
        c = self.category(cid)
        if c:
            c["hotkey"] = hotkey

    def remove_category(self, cid: str, delete_sounds: bool = False) -> None:
        ids = [cid] + [c["id"] for c in self._descendants(cid)]
        for sid in list(ids):
            self.data["categories"] = [c for c in self.data["categories"] if c["id"] != sid]
        for s in self.data["sounds"]:
            if s.get("categoryId") in ids:
                if delete_sounds:
                    self.remove_sound(s["id"])
                else:
                    s["categoryId"] = "default"
        for f in self.data["folders"]:
            if f.get("categoryId") in ids:
                f["categoryId"] = "default"
        if self.data.get("selected_category") in ids:
            self.data["selected_category"] = "default"

    def _descendants(self, cid: str) -> list[dict]:
        out = []
        for c in self.data["categories"]:
            if c.get("parentId") == cid:
                out.append(c)
                out.extend(self._descendants(c["id"]))
        return out

    def category_tree(self) -> list[dict]:
        counts: dict[str, int] = {}
        for s in self.data["sounds"]:
            counts[s.get("categoryId")] = counts.get(s.get("categoryId"), 0) + 1

        def count_rec(cid: str) -> int:
            total = counts.get(cid, 0)
            for c in self.data["categories"]:
                if c.get("parentId") == cid:
                    total += count_rec(c["id"])
            return total

        def build(parent: Optional[str]) -> list[dict]:
            return [
                {
                    "id": c["id"], "name": c["name"], "icon": c.get("icon", "folder"), "color": c.get("color"),
                    "parentId": c.get("parentId"),
                    "hotkey": c.get("hotkey"), "count": count_rec(c["id"]), "children": build(c["id"]),
                }
                for c in self.data["categories"]
                if c.get("parentId") == parent
            ]

        return build(None)

    def sounds_in_category(self, cid: str) -> list[dict]:
        ids = {cid} | {c["id"] for c in self._descendants(cid)}
        return [s for s in self.data["sounds"] if s.get("categoryId") in ids and not s.get("hidden")]

    # ---------- 声音 ----------
    def sound(self, sid: str) -> Optional[dict]:
        return next((s for s in self.data["sounds"] if s["id"] == sid), None)

    def all_sounds(self) -> list[dict]:
        return [s for s in self.data["sounds"] if not s.get("hidden")]

    def find_by_hotkey(self, hotkey: dict) -> list[dict]:
        key = hotkey_key(hotkey)
        return [s for s in self.data["sounds"] if s.get("hotkey") and hotkey_key(s["hotkey"]) == key]

    def add_sound(self, path: str, category_id: Optional[str] = None, title: Optional[str] = None, duration_ms: Optional[float] = None, artist: Optional[str] = None, source: str = "file", folder_id: Optional[str] = None, position: Optional[str] = None) -> dict:
        p = Path(path)
        existing = next((s for s in self.data["sounds"] if os.path.normcase(s["path"]) == os.path.normcase(path)), None)
        if existing:
            return existing
        entry = {
            "id": new_id(),
            "path": str(p),
            "title": title or p.stem,
            "artist": artist,
            "durationMs": duration_ms,
            "hotkey": None,
            "playCount": 0,
            "addedAt": int(time.time() * 1000),
            "lastPlayedAt": None,
            "favorite": False,
            "categoryId": category_id or self.data.get("selected_category") or "default",
            "source": source,
            "folderId": folder_id,
            "isVideo": p.suffix.lower() in VIDEO_EXTS,
            "missing": not p.exists(),
            "tags": [],
            "volume": None,  # None = 跟随全局；0.0–1.5 单独音量
            "playMode": None,  # None = 跟随全局；"speakers" | "mic" | "both"
            "voiceTrigger": "",  # 可选语音触发词
            "startSec": None,  # 片段区间起点（秒），None = 从头
            "endSec": None,  # 片段区间终点（秒），None = 到结尾
        }
        entry["py"] = search_py(entry["title"])
        if position == "begin":
            self.data["sounds"].insert(0, entry)
        else:
            self.data["sounds"].append(entry)
        return entry

    def set_sound_fields(self, sid: str, patch: dict) -> Optional[dict]:
        """更新单个声音的可选属性（tags / volume / playMode / voiceTrigger / 片段区间）。"""
        allowed = {"tags", "volume", "playMode", "voiceTrigger", "startSec", "endSec"}
        s = self.sound(sid)
        if not s:
            return None
        for k, v in patch.items():
            if k not in allowed:
                continue
            if k == "voiceTrigger":
                # 统一空值语义：遥控清空可能传 null，桌面存空串；库层一律归一为去空白空串
                s[k] = (str(v or "")).strip()
            elif k == "tags":
                s[k] = list(dict.fromkeys((str(t or "")).strip() for t in (v or []) if str(t or "").strip()))
            elif k in ("startSec", "endSec"):
                s[k] = _seg_sec(v)
            else:
                s[k] = v
        if "tags" in patch:
            s["py"] = search_py(s["title"] + " " + " ".join(s.get("tags") or []))
        return s

    def add_history(self, sid: str, by: str = "ui") -> None:
        self.data.setdefault("history", []).append({"id": sid, "at": int(time.time() * 1000), "by": by or "ui"})
        self.data["history"] = self.data["history"][-500:]

    def stats(self) -> dict:
        """统计面板数据：总播放次数、最常播放、按分类使用次数、最近 14 天趋势。"""
        by_cat: dict[str, int] = {}
        for s in self.data["sounds"]:
            c = self.category(s.get("categoryId") or "")
            by_cat[c["name"] if c else "未分类"] = by_cat.get(c["name"] if c else "未分类", 0) + int(s.get("playCount") or 0)
        recent = [s for s in self.data["sounds"] if s.get("lastPlayedAt")]
        recent.sort(key=lambda s: s["lastPlayedAt"] or 0, reverse=True)
        now = int(time.time() * 1000)
        days = []
        for i in range(13, -1, -1):
            start = now - (i + 1) * 86400000
            cnt = sum(1 for h in self.data.get("history", []) if start <= h["at"] < start + 86400000)
            days.append({"day": time.strftime("%m-%d", time.localtime((start + 86400000) / 1000)), "count": cnt})
        unused = [s for s in self.data["sounds"] if not s.get("playCount")]
        by_trigger: dict[str, int] = {}
        for h in self.data.get("history", []):
            k = h.get("by") or "ui"
            by_trigger[k] = by_trigger.get(k, 0) + 1
        trigger_names = {"ui": "界面点击", "hotkey": "热键", "remote": "手机遥控", "workflow": "任务流", "preview": "试听"}
        return {
            "total": len(self.data["sounds"]),
            "totalPlays": sum(int(s.get("playCount") or 0) for s in self.data["sounds"]),
            "byTrigger": [{"key": k, "name": trigger_names.get(k, k), "count": v} for k, v in sorted(by_trigger.items(), key=lambda kv: kv[1], reverse=True)],
            "top": [{"id": s["id"], "title": s["title"], "count": s.get("playCount") or 0} for s in sorted(self.data["sounds"], key=lambda s: s.get("playCount") or 0, reverse=True)[:10]],
            "byCategory": [{"name": k, "count": v} for k, v in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)],
            "recentDays": days,
            "unused": [{"id": s["id"], "title": s["title"]} for s in unused[:50]],
            "recent": [{"id": s["id"], "title": s["title"], "at": s.get("lastPlayedAt")} for s in recent[:10]],
        }

    # ---------- 任务流 ----------
    def workflows(self) -> list[dict]:
        return self.data.setdefault("workflows", [])

    def workflow_save(self, wf: dict) -> dict:
        wfs = self.workflows()
        wid = wf.get("id") or new_id()
        wf = dict(wf, id=wid)
        wf.setdefault("name", "新任务流")
        wf.setdefault("steps", [])
        wf.setdefault("repeat", 0)
        sched = wf.get("schedule")
        if sched:
            # 定时触发：{type: daily|interval, time: "HH:MM", intervalMin: 1-1440, enabled: bool}
            sched = {k: sched.get(k) for k in ("type", "time", "intervalMin", "enabled") if k in sched}
            if sched.get("type") not in ("daily", "interval"):
                raise ValueError("定时类型无效")
            if sched["type"] == "daily":
                if not isinstance(sched.get("time"), str) or not re.match(r"^\d{1,2}:\d{2}$", sched["time"]):
                    raise ValueError("每日触发时间格式应为 HH:MM")
            else:
                try:
                    sched["intervalMin"] = max(1, min(1440, int(sched.get("intervalMin") or 60)))
                except (TypeError, ValueError):
                    raise ValueError("间隔分钟数无效")
            wf["schedule"] = sched
        else:
            wf["schedule"] = None
        for i, st in enumerate(wf["steps"]):
            st.setdefault("delayMs", 0)
            st.setdefault("type", "sound")
            if st["type"] not in WF_STEP_TYPES:
                raise ValueError(f"第 {i + 1} 步的类型无效：{st['type']}")
            if st["type"] == "sound" and not self.sound(st.get("soundId")):
                raise ValueError(f"第 {i + 1} 步的声音不存在")
        idx = next((i for i, w in enumerate(wfs) if w["id"] == wid), None)
        if idx is None:
            wfs.append(wf)
        else:
            wfs[idx] = wf
        return wf

    def workflow_delete(self, wid: str) -> None:
        self.data["workflows"] = [w for w in self.workflows() if w["id"] != wid]

    # ---------- 配置迁移 ----------
    def export_config(self) -> dict:
        return {"app": "SoundDeck", "version": 2, "exportedAt": int(time.time() * 1000), "data": self.export()}

    def import_config(self, payload: dict) -> dict:
        data = payload.get("data") if isinstance(payload, dict) and "data" in payload else payload
        if not isinstance(data, dict) or not isinstance(data.get("sounds"), list):
            raise ValueError("不是有效的 SoundDeck 配置文件")
        self._backup("import")
        keep_path = {os.path.normcase(s["path"]) for s in self.data["sounds"]}
        # 重新映射 id，避免与现有库冲突：导入为合并而非覆盖
        remap: dict[str, str] = {}
        src_sounds = data.get("sounds", [])
        for s in src_sounds:
            if os.path.normcase(s.get("path", "")) in keep_path:
                remap[s["id"]] = next((e["id"] for e in self.data["sounds"] if os.path.normcase(e["path"]) == os.path.normcase(s["path"])), s["id"])
                continue
            old = s["id"]
            s = dict(s)
            s["id"] = new_id()
            remap[old] = s["id"]
            self.data["sounds"].append(s)
        for c in data.get("categories", []):
            if not any(x["name"] == c["name"] for x in self.data["categories"]):
                self.add_category(c["name"], None, c.get("color"), c.get("icon", "folder"))
        # 合并任务流/历史（按名字去重）
        for wf in data.get("workflows", []):
            if not any(w.get("name") == wf.get("name") for w in self.workflows()):
                wf = json.loads(json.dumps(wf, ensure_ascii=False))
                for st in wf.get("steps", []):
                    st["soundId"] = remap.get(st["soundId"], st["soundId"])
                self.workflows().append(wf)
        for h in data.get("history", [])[:200]:
            if h.get("id") in remap:
                self.data.setdefault("history", []).append({"id": remap[h["id"]], "at": h.get("at")})
        # 合并热键（按声音路径匹配）
        for s in self.data["sounds"]:
            ev = next((e for e in src_sounds if remap.get(e["id"]) == s["id"]), None)
            if ev and ev.get("hotkey") and not s.get("hotkey"):
                s["hotkey"] = ev["hotkey"]
        # 设置：导入文件里的 settings 覆盖本地
        if data.get("settings"):
            self.data["settings"] = self._merge_settings(data["settings"])
        return {"sounds": len(self.data["sounds"])}

    def remove_sound(self, sid: str) -> None:
        self.remove_sounds([sid])

    def remove_sounds(self, ids) -> list[str]:
        """批量移除声音（一次完成，调用方只需广播一次 library_changed）。返回实际移除的 id。"""
        ids = [i for i in dict.fromkeys(ids) if self.sound(i)]
        if not ids:
            return []
        drop = set(ids)
        self.data["sounds"] = [s for s in self.data["sounds"] if s["id"] not in drop]
        pages = self.data["hotbar"]["pages"]
        for page in pages:
            page[:] = [x for x in page if (x.get("soundId") if isinstance(x, dict) else x) not in drop]
        for sid in ids:
            self.data["hotbar"]["colors"].pop(sid, None)
        self.data["hotbar"]["hotkeys"] = [h for h in self.data["hotbar"]["hotkeys"] if h.get("soundId") not in drop]
        # 播放历史里的条目一并清理，避免「最近播放」出现幽灵条目
        if self.data.get("history"):
            self.data["history"] = [h for h in self.data["history"] if h.get("id") not in drop]
        return ids

    def move_sound(self, sid: str, category_id: str, index: Optional[int] = None) -> None:
        s = self.sound(sid)
        if s:
            s["categoryId"] = category_id
            if index is not None:
                self.data["sounds"].remove(s)
                self.data["sounds"].insert(max(0, min(index, len(self.data["sounds"]))), s)

    def set_hotkey(self, sid: str, hotkey: Optional[dict]) -> Optional[dict]:
        """设置热键；若被占用则清除占用者。返回被抢占的条目。"""
        if hotkey:
            key = hotkey_key(hotkey)
            for other in self.data["sounds"]:
                if other["id"] != sid and other.get("hotkey") and hotkey_key(other["hotkey"]) == key:
                    other["hotkey"] = None
                    self.emit("sound_updated", {"sound": other})
            for h in self.data["hotbar"]["hotkeys"]:
                if hotkey_key(h.get("hotkey")) == key and h.get("soundId") != sid:
                    self.data["hotbar"]["hotkeys"].remove(h)
            for c in self.data["categories"]:
                if c.get("hotkey") and hotkey_key(c["hotkey"]) == key:
                    c["hotkey"] = None
        s = self.sound(sid)
        if s:
            s["hotkey"] = hotkey
        return None

    def rename_sound(self, sid: str, new_title: str, sync_file: bool = True) -> dict:
        """重命名；sync_file=True 时同步重命名源文件（保留扩展名，冲突自动加序号）。"""
        s = self.sound(sid)
        if not s:
            raise ValueError("声音不存在")
        new_title = new_title.strip()
        if not new_title:
            raise ValueError("名称不能为空")
        old_path = Path(s["path"])
        if sync_file and old_path.exists():
            stem = sanitize_filename(new_title)
            target = old_path.with_name(stem + old_path.suffix)
            if os.path.normcase(str(target)) != os.path.normcase(str(old_path)):
                i = 2
                while target.exists():
                    target = old_path.with_name(f"{stem} ({i}){old_path.suffix}")
                    i += 1
                os.rename(old_path, target)
                s["path"] = str(target)
                s["title"] = target.stem
            else:
                s["title"] = stem
        else:
            s["title"] = new_title
            s["py"] = search_py(new_title + " " + " ".join(s.get("tags") or []))
        return s

    def bump_play(self, sid: str) -> None:
        s = self.sound(sid)
        if s:
            s["playCount"] = int(s.get("playCount") or 0) + 1
            s["lastPlayedAt"] = int(time.time() * 1000)

    def toggle_favorite(self, sid: str) -> Optional[bool]:
        s = self.sound(sid)
        if s:
            s["favorite"] = not s.get("favorite")
            return s["favorite"]
        return None

    def recent(self, limit: int = 20) -> list[dict]:
        items = [s for s in self.data["sounds"] if s.get("lastPlayedAt")]
        items.sort(key=lambda s: s["lastPlayedAt"] or 0, reverse=True)
        return items[:limit]

    def favorites(self) -> list[dict]:
        return [s for s in self.data["sounds"] if s.get("favorite")]

    def history_detail(self, limit: int = 500) -> list[dict]:
        """播放历史明细：补齐标题 / 分类 / 触发方式，幽灵条目（声音已删）自动剔除，按时间倒序。"""
        out: list[dict] = []
        for h in reversed(self.data.get("history", [])[-limit:]):
            s = self.sound(h.get("id"))
            if not s:
                continue
            cat = self.category(s.get("categoryId") or "")
            out.append({"id": s["id"], "title": s["title"], "category": cat["name"] if cat else "未分类", "by": h.get("by") or "ui", "at": h.get("at")})
        return out

    def batch_set_tags(self, ids, tags: list[str], mode: str = "set") -> int:
        """批量打标签：mode = add（追加）/ set（覆盖）/ remove（移除）。返回处理条数。"""
        tags = [str(t or "").strip() for t in tags if str(t or "").strip()]
        n = 0
        for sid in ids:
            s = self.sound(sid)
            if not s:
                continue
            cur = list(s.get("tags") or [])
            if mode == "add":
                s["tags"] = list(dict.fromkeys(cur + tags))
            elif mode == "remove":
                s["tags"] = [t for t in cur if t not in tags]
            else:
                s["tags"] = list(tags)
            s["py"] = search_py(s["title"] + " " + " ".join(s["tags"]))
            n += 1
        return n

    def reorder_categories(self, ordered_ids: list[str]) -> None:
        """按给定顺序重排顶层分类；子分类跟随父分类，不改变父子归属。"""
        cats = self.data["categories"]
        top = [c for c in cats if not c.get("parentId")]
        children = [c for c in cats if c.get("parentId")]
        rank = {cid: i for i, cid in enumerate(ordered_ids)}
        top.sort(key=lambda c: rank.get(c["id"], len(rank)))
        self.data["categories"] = top + children

    # ---------- 收藏夹分组 ----------
    def fav_groups(self) -> list[dict]:
        return self.data.setdefault("favGroups", [])

    def group_save(self, name: str, color: str = "#f5a524", gid: Optional[str] = None) -> dict:
        groups = self.fav_groups()
        g = next((x for x in groups if x["id"] == gid), None) if gid else None
        if g:
            g["name"] = (name or "").strip() or g["name"]
            if color:
                g["color"] = color
        else:
            g = {"id": new_id(), "name": (name or "").strip() or "收藏分组", "color": color, "soundIds": []}
            groups.append(g)
        return g

    def group_delete(self, gid: str) -> None:
        self.data["favGroups"] = [g for g in self.fav_groups() if g["id"] != gid]

    def group_toggle_sound(self, gid: str, sid: str) -> bool:
        g = next((x for x in self.fav_groups() if x["id"] == gid), None)
        if not g:
            return False
        ids = g.setdefault("soundIds", [])
        if sid in ids:
            ids.remove(sid)
            return False
        ids.append(sid)
        return True

    def search(self, query: str) -> list[dict]:
        q = query.strip().lower()
        if len(q) < 2:
            return []
        return [s for s in self.data["sounds"] if q in s["title"].lower() or q in (s.get("artist") or "").lower() or q in Path(s["path"]).name.lower() or q in (s.get("py") or "").lower() or any(q in t.lower() for t in (s.get("tags") or []))]

    def ensure_py(self) -> int:
        """为缺少拼音首字母字段的声音补齐（旧库升级时调用一次）。"""
        n = 0
        for s in self.data["sounds"]:
            if not s.get("py") or " " not in s["py"]:
                s["py"] = search_py(s["title"] + " " + " ".join(s.get("tags") or []))
                n += 1
            s.setdefault("tags", [])
            s.setdefault("volume", None)
            s.setdefault("playMode", None)
            s.setdefault("voiceTrigger", "")
            s.setdefault("startSec", None)
            s.setdefault("endSec", None)
        return n

    # ---------- 文件夹库 ----------
    def folders(self) -> list[dict]:
        return self.data["folders"]

    def add_folder(self, path: str, recursive: bool = True, category_id: Optional[str] = None, name: Optional[str] = None) -> dict:
        # 「复制为路径」带来的引号、首尾空白与正斜杠统一处理，避免路径校验失败
        raw = str(path).strip().strip('"').strip("'").strip().replace("/", "\\")
        p = Path(raw)
        if not p.is_dir():
            raise ValueError(f"路径不是文件夹或不存在：{p}")
        existing = next((f for f in self.data["folders"] if os.path.normcase(f["path"]) == os.path.normcase(str(p))), None)
        if existing:
            return existing
        cat_id = category_id
        if not cat_id:
            cat = self.add_category(name or p.name, None, "#2fb67c", "folder")
            cat_id = cat["id"]
        folder = {"id": new_id(), "path": str(p), "recursive": bool(recursive), "categoryId": cat_id, "lastScan": 0, "count": 0, "subcats": {}}
        self.data["folders"].append(folder)
        return folder

    def remove_folder(self, fid: str, remove_category: bool = False) -> None:
        f = next((x for x in self.data["folders"] if x["id"] == fid), None)
        if not f:
            return
        self.data["sounds"] = [s for s in self.data["sounds"] if s.get("folderId") != fid]
        self.data["folders"] = [x for x in self.data["folders"] if x["id"] != fid]
        if remove_category:
            self.remove_category(f["categoryId"], delete_sounds=False)

    def iter_media_files(self, folder: dict):
        root = Path(folder["path"])
        it = root.rglob("*") if folder.get("recursive", True) else root.glob("*")
        for p in it:
            if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
                yield p

    def _folder_subcat(self, folder: dict, subdir_rel: str) -> str:
        """把相对根目录的子目录映射为层级子分类（保留文件夹原有分区）；''/'.' 返回根分类。

        缓存存于 folder["subcats"]（normcase 相对路径 -> 分类 id），跨次扫描复用，逐级创建。
        """
        root_cat = folder["categoryId"]
        if not subdir_rel or subdir_rel == ".":
            return root_cat
        cache = folder.setdefault("subcats", {})
        parts = [x for x in re.split(r"[\\/]+", subdir_rel) if x and x != "."]
        if not parts:
            return root_cat
        parent = root_cat
        accum: list[str] = []
        for part in parts:
            accum.append(part)
            key = os.path.normcase("\\".join(accum))
            cid = cache.get(key)
            if not cid or not self.category(cid):
                cid = self.add_category(part, parent, "#2fb67c", "folder")["id"]
                cache[key] = cid
            parent = cid
        return parent

    def _prune_folder_subcats(self, folder: dict) -> None:
        """清理已无任何声音的自动子分类（自 deepest 向浅逐层删，保留根分类与仍有声音/手动分类）。"""
        cache = folder.get("subcats") or {}
        if not cache:
            return
        root_cat = folder["categoryId"]
        occupied = {s.get("categoryId") for s in self.data["sounds"]}
        for key in sorted(cache, key=lambda k: k.count("\\") + k.count("/"), reverse=True):
            cid = cache.get(key)
            if not cid or cid == root_cat or cid in occupied:
                continue
            if not self.category(cid):
                cache.pop(key, None)
                continue
            has_child = any(c.get("parentId") == cid for c in self.data["categories"])
            if not has_child:
                self.remove_category(cid, delete_sounds=False)
                cache.pop(key, None)

    def scan_folder(self, folder: dict, probe: Callable[[str], Optional[dict]]) -> dict:
        """同步文件夹内容到库：新增/移除/标记丢失，并把子文件夹层级保留为子分类。返回统计。"""
        root = Path(folder["path"])
        found: dict[str, Path] = {}
        for p in self.iter_media_files(folder):
            found[os.path.normcase(str(p))] = p
        stats = {"added": 0, "removed": 0, "updated": 0, "total": len(found)}
        existing = {os.path.normcase(s["path"]): s for s in self.data["sounds"] if s.get("folderId") == folder["id"]}
        for key, p in found.items():
            rel_dir = os.path.relpath(str(p.parent), str(root))
            target_cat = self._folder_subcat(folder, rel_dir)
            entry = existing.get(key)
            if entry is None:
                info = probe(str(p)) or {}
                self.add_sound(str(p), target_cat, title=p.stem, duration_ms=info.get("duration_ms"), artist=info.get("artist"), source="folder", folder_id=folder["id"])
                stats["added"] += 1
            else:
                entry["missing"] = False
                if entry.get("categoryId") != target_cat:
                    entry["categoryId"] = target_cat  # 文件被移动到别的子文件夹 → 跟随分区
                    stats["updated"] += 1
                if entry.get("title") != p.stem and entry.get("source") == "folder":
                    entry["title"] = p.stem  # 文件被外部重命名 → 跟随
                    stats["updated"] += 1
                if entry.get("durationMs") is None:
                    info = probe(str(p)) or {}
                    entry["durationMs"] = info.get("duration_ms")
                    entry["artist"] = info.get("artist")
        for key, entry in existing.items():
            if key not in found:
                self.remove_sound(entry["id"])
                stats["removed"] += 1
        self._prune_folder_subcats(folder)
        folder["lastScan"] = int(time.time() * 1000)
        folder["count"] = len(found)
        return stats

    def rescan_missing(self) -> int:
        """检查标记丢失的文件是否回来了。"""
        n = 0
        for s in self.data["sounds"]:
            if s.get("missing") and Path(s["path"]).exists():
                s["missing"] = False
                n += 1
        return n

    # ---------- 热栏 ----------
    def hotbar_pages(self) -> list[list[dict]]:
        pages = []
        by_id = {s["id"]: s for s in self.data["sounds"]}
        for page in self.data["hotbar"]["pages"]:
            pages.append([by_id[x] for x in page if x in by_id])
        return pages

    def hotbar_add(self, sid: str, page: int = 0) -> None:
        pages = self.data["hotbar"]["pages"]
        while len(pages) <= page:
            pages.append([])
        if all(x != sid for x in pages[page]):
            pages[page].append(sid)

    def hotbar_remove(self, sid: str) -> None:
        for page in self.data["hotbar"]["pages"]:
            page[:] = [x for x in page if x != sid]

    def hotbar_set_color(self, sid: str, color: Optional[str]) -> None:
        if color:
            self.data["hotbar"]["colors"][sid] = color
        else:
            self.data["hotbar"]["colors"].pop(sid, None)

    def hotbar_hotkey_for(self, sid: str) -> Optional[dict]:
        return next((h.get("hotkey") for h in self.data["hotbar"]["hotkeys"] if h.get("soundId") == sid), None)

    def hotbar_set_hotkey(self, sid: str, hotkey: Optional[dict]) -> None:
        self.data["hotbar"]["hotkeys"] = [h for h in self.data["hotbar"]["hotkeys"] if h.get("soundId") != sid]
        if hotkey:
            self.data["hotbar"]["hotkeys"].append({"soundId": sid, "hotkey": hotkey})

    # ---------- 设置 ----------
    @property
    def settings(self) -> dict:
        return self.data["settings"]

    def update_settings(self, patch: dict) -> dict:
        def merge(dst: dict, src: dict) -> None:
            for k, v in src.items():
                if isinstance(v, dict) and isinstance(dst.get(k), dict):
                    merge(dst[k], v)
                else:
                    dst[k] = v

        merge(self.data["settings"], patch or {})
        return self.data["settings"]

    # ---------- 导入/导出 ----------
    def export(self) -> dict:
        return json.loads(json.dumps(self.data, ensure_ascii=False))

    def import_soundpad(self, categories_xml_sounds: list[dict], target_dir: Optional[str] = None) -> int:
        """从 Soundpad 分类树（适配器解析结果）导入声音引用（不复制文件）。"""
        n = 0
        for cat in categories_xml_sounds:
            cid = None
            if cat.get("name"):
                c = next((c for c in self.data["categories"] if c["name"] == cat["name"]), None)
                cid = (c or self.add_category(cat["name"], None, "#8b5cf6", "star"))["id"]
            for t in cat.get("sounds", []):
                path = t.get("path")
                if path and Path(path).exists():
                    self.add_sound(path, cid, title=t.get("title") or Path(path).stem, artist=t.get("artist"), source="import")
                    n += 1
        return n


# ---------- 热键表示 ----------
MOD_NAMES = {"ctrl", "alt", "shift", "win"}


def hotkey_key(h: Optional[dict]) -> str:
    """规范化热键 → 唯一字符串，便于比对。"""
    if not h:
        return ""
    mods = sorted(m.lower() for m in (h.get("mods") or []) if m)
    key = (h.get("key") or "").lower()
    kind = h.get("kind", "key")
    if kind == "numpad":
        return f"numpad:{'+'.join(mods)}:{h.get('code', '')}"
    return f"{kind}:{'+'.join(mods)}:{key}"


def hotkey_label(h: Optional[dict]) -> str:
    if not h:
        return ""
    parts = [m.upper() if m.lower() == "win" else m.capitalize() for m in (h.get("mods") or [])]
    if h.get("kind") == "mouse":
        names = {"1": "Left", "2": "Right", "3": "Middle", "4": "Mouse4", "5": "Mouse5"}
        parts.append("Mouse " + names.get(str(h.get("key")), str(h.get("key"))))
    elif h.get("kind") == "numpad":
        parts.append("Num " + str(h.get("code")))
    else:
        parts.append(str(h.get("key", "")).upper())
    return " + ".join(p for p in parts if p)
