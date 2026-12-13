"""语音按键配置存储：独立目录、原子写、`.bak`、整份快照滚动与损坏自愈。

与声音库 `library.json` 平级但完全隔离：
- `voice_keys/settings.json`  全局开关 / 冷却 / 默认 Profile / 全局黑白名单
- `voice_keys/profiles/<id>.json`  每个游戏一套规则
- `voice_keys/backups/<时间戳>-<原因>/`  整份快照，自动保留最近 8 份

损坏自愈：主文件读坏时优先从 `.bak` 恢复，坏文件另存为 `.corrupt-<时间戳>`；
向前兼容：不认识的字段原样保留、回写时不丢。
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Optional

from . import logs
from .voice_keys_model import clean_profile, normalize_process

MAX_SNAPSHOTS = 8

DEFAULT_SETTINGS: dict = {
    "enabled": False,        # 功能总开关，默认关闭，手动开启
    "cooldown": 2.0,         # 同一规则冷却秒数
    "defaultProfile": "",    # 无进程匹配时套用的 Profile id
    "blacklist": [],         # 全局黑名单进程（归一化后）
    "whitelist": [],         # 全局白名单进程（归一化后）
}


class VoiceKeysStore:
    def __init__(self, data_dir: Path) -> None:
        self.root = Path(data_dir) / "voice_keys"
        self.profiles_dir = self.root / "profiles"
        self.backup_dir = self.root / "backups"
        self.root.mkdir(parents=True, exist_ok=True)
        self.profiles_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self._settings: Optional[dict] = None

    # ---------- 底层读写 ----------

    @staticmethod
    def _atomic_write(path: Path, payload: dict) -> None:
        tmp = path.with_suffix(path.suffix + ".tmp")
        bak = path.with_suffix(path.suffix + ".bak")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        # 旧文件留一份 .bak，供损坏自愈回退；首存时也补一份良好副本
        if path.exists():
            shutil.copy2(path, bak)
        tmp.replace(path)
        if not bak.exists():
            shutil.copy2(path, bak)

    def _read_json(self, path: Path, default: dict) -> dict:
        if not path.exists():
            return dict(default)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            logs.warn("语音按键配置损坏，尝试从备份恢复：%s", exc)
            # 先把坏文件留档，便于事后排查，再尝试从 .bak 恢复
            corrupt = path.with_suffix(f".corrupt-{time.strftime('%Y%m%d-%H%M%S')}")
            try:
                shutil.copy2(path, corrupt)
            except Exception:
                pass
            bak = path.with_suffix(path.suffix + ".bak")
            if bak.exists():
                try:
                    restored = json.loads(bak.read_text(encoding="utf-8"))
                    tmp = path.with_suffix(path.suffix + ".tmp")
                    tmp.write_text(json.dumps(restored, ensure_ascii=False, indent=2), encoding="utf-8")
                    tmp.replace(path)
                    return restored
                except Exception:
                    pass
            return dict(default)

    # ---------- 全局设置 ----------

    def settings_path(self) -> Path:
        return self.root / "settings.json"

    def load_settings(self) -> dict:
        if self._settings is None:
            data = self._read_json(self.settings_path(), DEFAULT_SETTINGS)
            merged = dict(DEFAULT_SETTINGS)
            merged.update(data)
            merged["blacklist"] = [normalize_process(x) for x in (merged.get("blacklist") or []) if normalize_process(x)]
            merged["whitelist"] = [normalize_process(x) for x in (merged.get("whitelist") or []) if normalize_process(x)]
            self._settings = merged
        return self._settings

    def save_settings(self, settings: dict) -> dict:
        cur = self.load_settings()
        cur.update(settings)
        cur["blacklist"] = [normalize_process(x) for x in (cur.get("blacklist") or []) if normalize_process(x)]
        cur["whitelist"] = [normalize_process(x) for x in (cur.get("whitelist") or []) if normalize_process(x)]
        self._atomic_write(self.settings_path(), cur)
        self._settings = cur
        return cur

    # ---------- Profile ----------

    def _profile_path(self, pid: str) -> Path:
        return self.profiles_dir / f"{pid}.json"

    def list_profiles(self) -> list[dict]:
        out: list[dict] = []
        for f in sorted(self.profiles_dir.glob("*.json")):
            data = self._read_json(f, {})
            if isinstance(data, dict) and data.get("id"):
                out.append(clean_profile(data))
        return out

    def get_profile(self, pid: str) -> Optional[dict]:
        f = self._profile_path(pid)
        if not f.exists():
            return None
        data = self._read_json(f, {})
        if not isinstance(data, dict) or not data.get("id"):
            return None
        return clean_profile(data)

    def save_profile(self, profile: dict) -> dict:
        p = clean_profile(profile)
        self._atomic_write(self._profile_path(p["id"]), p)
        return p

    def delete_profile(self, pid: str) -> bool:
        f = self._profile_path(pid)
        if not f.exists():
            return False
        f.unlink()
        bak = f.with_suffix(f.suffix + ".bak")
        if bak.exists():
            bak.unlink()
        return True

    # ---------- 快照 ----------

    def snapshot(self, reason: str = "manual") -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        dest = self.backup_dir / f"{stamp}-{reason}"
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copytree(self.profiles_dir, dest / "profiles", dirs_exist_ok=True)
        if self.settings_path().exists():
            shutil.copy2(self.settings_path(), dest / "settings.json")
        self._prune_snapshots()
        return dest

    def list_snapshots(self) -> list[str]:
        return sorted((d.name for d in self.backup_dir.iterdir() if d.is_dir()), reverse=True)

    def restore_snapshot(self, name: str) -> bool:
        src = self.backup_dir / name
        if not src.is_dir():
            return False
        # 回滚前先留一份当前状态，避免误恢复无法撤销
        self.snapshot("before-restore")
        if (src / "profiles").exists():
            shutil.rmtree(self.profiles_dir, ignore_errors=True)
            shutil.copytree(src / "profiles", self.profiles_dir, dirs_exist_ok=True)
        if (src / "settings.json").exists():
            shutil.copy2(src / "settings.json", self.settings_path())
        self._settings = None
        return True

    def _prune_snapshots(self) -> None:
        dirs = sorted((d for d in self.backup_dir.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
        for d in dirs[MAX_SNAPSHOTS:]:
            shutil.rmtree(d, ignore_errors=True)
