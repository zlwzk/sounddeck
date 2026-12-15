"""FastAPI 服务：桌面 UI / 手机遥控页 / REST / WebSocket / Soundpad 兼容命名管道。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import socket
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import media, logs, lan, usb
from .voice import VoiceTrigger, download_model
from .voice_keys import VoiceKeys
from .engine import Engine
from .hotkeys import SPECIAL_ACTIONS, capture_next_hotkey, validate_hotkey
from .library import Library, fmt_duration, hotkey_label

WEB_DIR = Path(__file__).resolve().parent / "web"
PIPE_NAME = "sounddeck_remote_control"
RELEASE_URL = "https://github.com/zlwzk/sounddeck/releases/latest"


def _check_hotkey(hk) -> None:
    """保存热键前做黑名单二次校验：拒绝 Alt+F4 / Win 组合 / 游戏常用键等。"""
    if not hk:
        return
    ok, reason = validate_hotkey(hk)
    if not ok:
        raise HTTPException(400, reason)


def parse_release_assets(assets: list) -> dict:
    """从 GitHub Release 资产列表挑出安装包与绿色单文件直链。"""
    installer_url = portable_url = ""
    for asset in assets or []:
        name = (asset.get("name") or "").lower()
        link = asset.get("browser_download_url") or ""
        if "setup" in name and name.endswith(".exe"):
            installer_url = link
        elif name.endswith(".exe") and "setup" not in name:
            portable_url = link
    return {"installer_url": installer_url, "portable_url": portable_url}


def _ver_tuple(v: str) -> tuple:
    out = []
    for part in re.split(r"[.\-+]", v or ""):
        out.append(int(part) if part.isdigit() else 0)
    return tuple(out)


def get_lan_addresses() -> list[tuple[str, str]]:
    """兼容旧调用：返回 [(通道名, IPv4)]，优先局域网 / 热点 / USB。"""
    out: list[tuple[str, str]] = []
    for ip in lan.lan_ips() + lan.hotspot_ips() + lan.usb_ips():
        out.append((lan.classify(ip) and {"lan": "局域网", "hotspot": "电脑热点", "usb": "USB 共享"}[lan.classify(ip)], ip))
    if not out:
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            out.append(("局域网", s.getsockname()[0]))
            s.close()
        except Exception:
            pass
    return out


class App:
    """组合：库 + 引擎 + 热键 + 服务。"""

    def __init__(self, data_dir: Path, host: str = "127.0.0.1") -> None:
        self._update_cache: Optional[tuple[float, dict]] = None
        self._last_cache_check: float = 0.0
        self.lib = Library(data_dir)
        self.engine = Engine(self.lib)
        self.host = host
        self.port = int(self.lib.settings.get("remote", {}).get("port") or 0) or 17890
        self.token = self.lib.settings.get("remote", {}).get("token") or uuid.uuid4().hex[:12]
        self.lib.settings.setdefault("remote", {})["token"] = self.token
        self.clients: set[WebSocket] = set()
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.api = FastAPI(title="SoundDeck")

        @self.api.middleware("http")
        async def _log_requests(request: Request, call_next):
            # 所有 /api 请求写入 app.log：方法 / 路径 / 状态 / 耗时；异常带栈。前端 /api/log 自身不记录，避免递归刷屏
            if request.url.path == "/api/log":
                return await call_next(request)
            t0 = time.perf_counter()
            try:
                resp = await call_next(request)
            except Exception as exc:
                logs.error(f"API {request.method} {request.url.path} 异常", exc)
                raise
            if request.url.path.startswith("/api"):
                ms = (time.perf_counter() - t0) * 1000
                line = f"API {request.method} {request.url.path} -> {resp.status_code} {ms:.0f}ms"
                if request.method in ("POST", "PATCH", "DELETE", "PUT") and resp.status_code >= 400:
                    logs.warn(line)
                else:
                    logs.info(line)
            return resp
        self.hotkeys = None
        self.overlay = None  # 由 app.py 注入（悬浮窗控制器）
        self.voice = VoiceTrigger(self)
        self.vk = VoiceKeys(self)
        self._queue: asyncio.Queue = None
        self._build_routes()
        self.engine.on_event(self._on_engine_event)
        self.lib.listeners.append(self._on_lib_event)
        threading.Thread(target=self._pipe_server, daemon=True, name="sd-pipe").start()
        threading.Thread(target=self._compat_pipe_server, daemon=True, name="sd-pipe-compat").start()
        # 任务流定时触发：每 15 秒检查一次「每日 HH:MM」与「每 N 分钟」
        self._sched_last: dict[str, float] = {}
        threading.Thread(target=self._schedule_loop, daemon=True, name="sd-schedule").start()
        # USB 直连守护：插线授权后自动建立/修复 adb reverse，重插即自愈
        threading.Thread(target=self._usb_watchdog, daemon=True, name="sd-usb-watchdog").start()

    def _usb_watchdog(self) -> None:
        """后台自动桥接：检测到已授权设备即建立 reverse；规则丢失 / 重插后自动重建。"""
        while True:
            time.sleep(3)
            try:
                if not usb.adb_path():
                    continue
                usb.ensure_reverse(self.port)
            except Exception:  # noqa: BLE001 守护线程不得崩溃
                pass

    def _schedule_loop(self) -> None:
        import datetime as _dt

        while True:
            time.sleep(15)
            try:
                now = _dt.datetime.now()
                for wf in list(self.lib.workflows()):
                    sc = wf.get("schedule") or {}
                    if not sc.get("enabled", True) or not wf.get("steps"):
                        continue
                    wid = wf["id"]
                    last = self._sched_last.get(wid, 0.0)
                    due = False
                    if sc.get("type") == "daily":
                        hh, mm = (int(x) for x in str(sc.get("time", "0:00")).split(":"))
                        if (now.hour, now.minute) == (hh, mm):
                            if _dt.datetime.fromtimestamp(last).date() != now.date():
                                due = True
                    elif sc.get("type") == "interval":
                        if last == 0.0:
                            self._sched_last[wid] = time.time()  # 首次从启动后开始计间隔
                        elif time.time() - last >= float(sc.get("intervalMin", 60)) * 60:
                            due = True
                    if not due:
                        continue
                    if self.engine.workflow:  # 有任务流正在运行则跳过本次
                        logs.warn("定时触发跳过（有任务流在运行）: %s", wf.get("name"))
                        self._sched_last[wid] = time.time()
                        continue
                    self._sched_last[wid] = time.time()
                    logs.info("定时触发任务流: %s", wf.get("name"))
                    threading.Thread(target=self._run_scheduled, args=(wid,), daemon=True, name="sd-sched-run").start()
            except Exception as exc:
                logs.error("定时任务检查异常", exc)

    def _run_scheduled(self, wid: str) -> None:
        try:
            self.engine.workflow_run(wid)
        except Exception as exc:
            logs.error(f"定时任务流运行失败 {wid}", exc)

    # ---------- 事件分发 ----------
    def _broadcast(self, event: str, data: dict) -> None:
        if self.loop and self._queue is not None:
            self.loop.call_soon_threadsafe(self._queue.put_nowait, (event, data))

    def _on_engine_event(self, event: str, data: dict) -> None:
        self._broadcast(event, data)

    def _on_lib_event(self, event: str, data: dict) -> None:
        self.lib.save()
        self._broadcast(event, data)

    async def _fanout(self) -> None:
        while True:
            event, data = await self._queue.get()
            msg = json.dumps({"type": event, "data": data}, ensure_ascii=False)
            dead = []
            for ws in list(self.clients):
                try:
                    await ws.send_text(msg)
                except Exception:
                    dead.append(ws)
            for d in dead:
                self.clients.discard(d)

    # ---------- 启动 ----------
    def start(self) -> None:
        import uvicorn

        self._queue = asyncio.Queue()

        async def serve() -> None:
            self.loop = asyncio.get_running_loop()
            asyncio.create_task(self._fanout())
            config = uvicorn.Config(self.api, host="0.0.0.0", port=self.port, log_level="warning", lifespan="off", log_config=None)
            server = uvicorn.Server(config)
            await server.serve()

        threading.Thread(target=lambda: asyncio.run(serve()), daemon=True, name="sd-server").start()
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        self.engine.configure_outputs()
        if self.voice.enabled():
            threading.Thread(target=self.voice.apply, daemon=True, name="sd-voice-start").start()  # 首次可能需下载模型，不阻塞启动
        self.vk.apply()  # 语音按键：按持久化开关启停进程监控（默认关闭）
        from .hotkeys import HotkeyManager

        self.hotkeys = HotkeyManager(self.lib, self.engine, self.handle_action, lambda: self._broadcast("hotkeys", {"enabled": self.hotkeys.enabled}))
        self.hotkeys.install_numcode()
        self.hotkeys.rebuild()

        def _deferred_init() -> None:
            # 拼音补齐 / 旧库一次性迁移 / 缓存清理均非首次播放所必需，放后台避免拖慢启动
            try:
                self.lib.ensure_py()
                self._migrate_folder_partitions()
                media.cleanup_cache()
            except Exception:
                pass

        threading.Thread(target=_deferred_init, daemon=True, name="sd-deferred-init").start()
        self._start_watchdog()

    def _migrate_folder_partitions(self) -> None:
        """v1.3.3：把旧的扁平文件夹库一次性按子文件夹层级重新分区（仅执行一次）。"""
        if self.lib.data.get("folder_partition_v2"):
            return
        try:
            for f in self.lib.folders():
                if f.get("recursive", True):
                    self.lib.scan_folder(f, self._probe)
            self.lib.data["folder_partition_v2"] = True
            self.lib.save()
        except Exception:
            pass

    # ---------- 文件夹库实时同步 ----------
    def _start_watchdog(self) -> None:
        """后台轮询文件夹库（每 3 秒比对 mtime+size）；连续两轮稳定后才重扫，拷贝中途不抖动。"""
        self._snapshots: dict[str, dict[str, tuple[int, int]]] = {}
        self._last_raw: dict[str, dict[str, tuple[int, int]]] = {}

        def snap(folder: dict) -> dict[str, tuple[int, int]]:
            out: dict[str, tuple[int, int]] = {}
            try:
                for p in self.lib.iter_media_files(folder):
                    try:
                        st = os.stat(p)
                        out[str(p)] = (st.st_mtime_ns, st.st_size)
                    except OSError:
                        pass
            except Exception:
                pass
            return out

        def loop() -> None:
            while True:
                time.sleep(3.0)
                try:
                    if not self.lib.settings.get("watch_folders", True):
                        continue
                    changed = False
                    for folder in self.lib.folders():
                        fid = folder["id"]
                        cur = snap(folder)
                        prev_raw = self._last_raw.get(fid)
                        stable = self._snapshots.get(fid)
                        self._last_raw[fid] = cur
                        if stable is None or prev_raw is None:
                            self._snapshots[fid] = cur
                            continue
                        if cur != prev_raw:
                            continue  # 仍在变动，等下一轮稳定
                        if cur == stable:
                            continue
                        r = self._scan(folder)
                        self.lib.save()
                        self._snapshots[fid] = cur
                        if r.get("added") or r.get("removed") or r.get("updated"):
                            changed = True
                    if changed:
                        self._broadcast("library_changed", {"source": "watchdog"})
                except Exception:
                    pass

        threading.Thread(target=loop, daemon=True, name="sd-watchdog").start()

    def handle_action(self, action: str, arg=None) -> None:
        e = self.engine
        s = self.lib.settings
        if action == "stop":
            e.stop()
        elif action == "play_pause":
            e.toggle_pause()
        elif action == "play_selected":
            sel = self.lib.sound(self.lib.data.get("selected_sound") or "")
            if sel:
                e.play_sound(sel)
        elif action == "prev":
            e.prev_sound()
        elif action == "next":
            e.next_sound()
        elif action == "random":
            e.play_random(self.lib.data.get("selected_category") or None)
        elif action == "random_all":
            e.play_random(None)
        elif action in ("prev_category", "next_category"):
            cats = [c["id"] for c in self.lib.categories()]
            cur = self.lib.data.get("selected_category")
            i = cats.index(cur) if cur in cats else 0
            self.lib.data["selected_category"] = cats[(i + (1 if action == "next_category" else -1)) % len(cats)]
            self._broadcast("category_selected", {"id": self.lib.data["selected_category"]})
        elif action == "start_recording":
            try:
                e.start_recording(s.get("recorder", {}).get("source", "speakers"))
            except Exception as exc:
                self._broadcast("error", {"message": str(exc)})
        elif action == "stop_recording":
            e.stop_recording()
        elif action == "jump_back":
            e.jump(-float(s.get("jump_seconds", 5)) * 1000)
        elif action == "jump_forward":
            e.jump(float(s.get("jump_seconds", 5)) * 1000)
        elif action == "volume_down":
            e.set_speaker_volume(s["speaker_volume"] - 0.05)
        elif action == "volume_up":
            e.set_speaker_volume(s["speaker_volume"] + 0.05)
        elif action == "mute":
            s["speaker_volume"] = 0.0 if s.get("speaker_volume", 1) > 0 else 1.0
            e.apply_volumes()
        elif action == "mic_mute":
            e.set_user_mic_muted(not e.mic_muted)
        elif action == "mode_default":
            s["play_mode"] = "both"
        elif action == "mode_speakers":
            s["play_mode"] = "speakers"
        elif action == "mode_mic":
            s["play_mode"] = "mic"
        elif action == "mode_next":
            order = ["both", "speakers", "mic"] if any(k.startswith("mic") for k in e.outputs) else ["both", "speakers"]
            i = order.index(s.get("play_mode", "both")) if s.get("play_mode") in order else 0
            s["play_mode"] = order[(i + 1) % len(order)]
        elif action == "toggle_autokeys":
            s.setdefault("autokeys", {})["enabled"] = not s.get("autokeys", {}).get("enabled")
        elif action == "toggle_hotkeys":
            self.hotkeys.toggle()
        elif action == "repeat":
            s["repeat"] = not s.get("repeat")
        elif action == "continue":
            s["continue_playback"] = not s.get("continue_playback")
        elif action == "stop_all":
            e.stop_all()
        elif action == "overlay":
            if self.overlay:
                self.overlay.toggle()
        elif action == "queue_selected":
            sel = self.lib.sound(self.lib.data.get("selected_sound") or "")
            if sel:
                e.queue_add(sel["id"])
        self._broadcast("state", e.state())

    # ---------- 路由 ----------
    def _build_routes(self) -> None:
        api = self.api

        def auth_ok(request: Request) -> bool:
            if self.lib.settings.get("remote", {}).get("enabled", True) is False:
                return request.client.host in ("127.0.0.1", "::1")
            return True

        @api.middleware("http")
        async def _(request: Request, call_next):
            resp = await call_next(request)
            # 前端资源不缓存，保证升级/刷新后立即生效
            if request.url.path == "/" or request.url.path.startswith(("/static", "/remote", "/overlay", "/sw.js", "/manifest")):
                resp.headers["Cache-Control"] = "no-cache"
            return resp

        @api.get("/", response_class=HTMLResponse)
        async def index():
            return (WEB_DIR / "index.html").read_text(encoding="utf-8")

        @api.get("/remote", response_class=HTMLResponse)
        async def remote():
            return (WEB_DIR / "remote.html").read_text(encoding="utf-8")

        @api.get("/overlay", response_class=HTMLResponse)
        async def overlay():
            return (WEB_DIR / "overlay.html").read_text(encoding="utf-8")

        @api.get("/manifest.json")
        async def manifest():
            return FileResponse(WEB_DIR / "manifest.json")

        @api.get("/sw.js")
        async def sw():
            return FileResponse(WEB_DIR / "sw.js")

        @api.get("/icon-{size}.png")
        async def icon(size: int):
            p = WEB_DIR / f"icon-{size}.png"
            if p.exists():
                return FileResponse(p)
            raise HTTPException(404)

        api.mount("/static", StaticFiles(directory=str(WEB_DIR)), name="static")

        @api.websocket("/ws")
        async def ws_endpoint(ws: WebSocket):
            await ws.accept()
            self.clients.add(ws)
            try:
                await ws.send_text(json.dumps({"type": "state", "data": self.engine.state()}, ensure_ascii=False))
                while True:
                    msg = await ws.receive_text()
                    try:
                        req = json.loads(msg)
                    except Exception:
                        continue
                    if req.get("type") == "action":
                        await asyncio.to_thread(self.handle_action, req.get("action"))
            except WebSocketDisconnect:
                pass
            finally:
                self.clients.discard(ws)

        # ---------- 日志 ----------
        @api.post("/api/log")
        async def ui_log(request: Request):
            """前端上报错误：{level, message, stack, url}"""
            try:
                b = await request.json()
                logs.ui(str(b.get("level", "error")), str(b.get("message", ""))[:500], str(b.get("stack", "")), {"url": b.get("url", "")})
            except Exception:
                pass
            return {"ok": True}

        @api.get("/api/logs")
        async def logs_tail(lines: int = 200):
            return {"path": str(logs.LOG_PATH), "lines": logs.tail(int(lines))}

        @api.post("/api/logs/open")
        async def logs_open():
            logs.LOG_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(logs.LOG_DIR))  # type: ignore[attr-defined]
            return {"ok": True}

        @api.get("/api/state")
        async def state():
            return self.engine.state()

        @api.get("/api/library")
        async def library():
            return {
                "categories": self.lib.category_tree(),
                "sounds": self.lib.all_sounds(),
                "folders": self.lib.folders(),
                "hotbar": self.lib.export()["hotbar"],
                "groups": self.lib.fav_groups(),
                "settings": self.lib.settings,
                "selectedCategory": self.lib.data.get("selected_category"),
                "selectedSound": self.lib.data.get("selected_sound"),
            }

        @api.get("/api/settings")
        async def get_settings():
            # 启动时前端用此接口恢复语言 / 密度（之前只有 POST，导致「中/EN」按钮看似无效）
            return self.lib.settings

        @api.get("/api/hotkeys/conflicts")
        async def hotkey_conflicts():
            return {"conflicts": self.hotkeys.conflicts() if self.hotkeys else []}

        @api.post("/api/settings")
        async def settings(request: Request):
            patch = await request.json()
            for _act, _hk in (patch.get("special_hotkeys") or {}).items():
                _check_hotkey(_hk)
            old_devices = (self.lib.settings.get("speaker_device"), self.lib.settings.get("mic_device"), tuple(self.lib.settings.get("mic_devices") or []))
            self.lib.update_settings(patch)
            changed = old_devices != (self.lib.settings.get("speaker_device"), self.lib.settings.get("mic_device"), tuple(self.lib.settings.get("mic_devices") or []))
            if changed:
                await asyncio.to_thread(self.engine.configure_outputs)
            self.engine.apply_volumes()
            if self.hotkeys:
                self.hotkeys.rebuild()
            self.lib.save()
            self._broadcast("state", self.engine.state())
            self._broadcast("theme", {"theme": self.lib.settings.get("theme", "dark"), "density": self.lib.settings.get("density", "comfortable")})
            if self.overlay:
                try:
                    await asyncio.to_thread(self.overlay.apply_mode)
                except Exception:
                    pass
            return self.lib.settings

        @api.get("/api/devices")
        async def devices():
            self.engine.refresh_devices()
            return await asyncio.to_thread(self.engine.configure_outputs)

        @api.get("/api/record-devices")
        async def record_devices():
            self.engine.refresh_devices()
            return [d for d in self.engine.devices if d["is_input"] and d["enabled"]]

        # ---------- 麦克风测试（电平对照） ----------
        @api.get("/api/mic/test")
        async def mic_test_status():
            return await asyncio.to_thread(self.engine.mic_test_status)

        @api.post("/api/mic/test")
        async def mic_test_toggle(request: Request):
            body = await request.json() if await request.body() else {}
            if body.get("active"):
                return await asyncio.to_thread(self.engine.start_mic_test)
            return await asyncio.to_thread(self.engine.stop_mic_test)

        # ---------- 语音识别触发 ----------
        @api.get("/api/voice/status")
        async def voice_status():
            return await asyncio.to_thread(self.voice.state)

        @api.post("/api/voice/enable")
        async def voice_enable(request: Request):
            body = await request.json() if await request.body() else {}
            return self.voice.set_enabled(bool(body.get("enabled")))

        @api.post("/api/voice/config")
        async def voice_config(request: Request):
            body = await request.json() if await request.body() else {}
            c = self.voice.cfg()
            if "device" in body:
                c["device"] = body["device"] or None
            if "mode" in body:
                c["mode"] = body["mode"]
            if "cooldown" in body:
                c["cooldown"] = max(0.5, min(30, float(body["cooldown"] or 2)))
            self.lib.save()
            if self.voice.enabled():
                await asyncio.to_thread(self.voice.restart)
            return self.voice.state()

        @api.post("/api/voice/model/download")
        async def voice_model_download():
            def _dl():
                try:
                    download_model(lambda p: setattr(self.voice, "download_progress", p))
                except Exception as exc:
                    logs.error("语音模型下载失败", exc)
                    raise HTTPException(500, f"下载失败：{exc}")

            await asyncio.to_thread(_dl)
            if self.voice.enabled():
                self.voice.apply()
            return self.voice.state()

        # ---------- 语音按键（VoiceKeys） ----------
        @api.get("/api/vk/status")
        async def vk_status():
            return await asyncio.to_thread(self.vk.state)

        @api.post("/api/vk/enable")
        async def vk_enable(request: Request):
            body = await request.json() if await request.body() else {}
            return await asyncio.to_thread(self.vk.set_enabled, bool(body.get("enabled")))

        @api.get("/api/vk/profiles")
        async def vk_profiles():
            return await asyncio.to_thread(self.vk.list_profiles)

        @api.post("/api/vk/profiles")
        async def vk_save_profile(request: Request):
            body = await request.json() if await request.body() else {}
            return await asyncio.to_thread(self.vk.save_profile, body)

        @api.delete("/api/vk/profiles/{pid}")
        async def vk_delete_profile(pid: str):
            ok = await asyncio.to_thread(self.vk.delete_profile, pid)
            if not ok:
                raise HTTPException(404, "配置不存在")
            return {"deleted": pid}

        @api.post("/api/vk/settings")
        async def vk_settings(request: Request):
            body = await request.json() if await request.body() else {}
            return await asyncio.to_thread(self.vk.store.save_settings, body)

        @api.post("/api/categories")
        async def add_category(request: Request):
            body = await request.json()
            c = self.lib.add_category(body.get("name") or "新分类", body.get("parentId"), body.get("color"), body.get("icon") or "folder")
            self.lib.emit("library_changed", {})
            return c

        @api.patch("/api/categories/{cid}")
        async def patch_category(cid: str, request: Request):
            body = await request.json()
            c = self.lib.category(cid)
            if not c:
                raise HTTPException(404)
            if "name" in body:
                self.lib.rename_category(cid, body["name"])
            if "hotkey" in body:
                _check_hotkey(body["hotkey"])
                self.lib.set_category_hotkey(cid, body["hotkey"])
                if self.hotkeys:
                    self.hotkeys.rebuild()
            if "color" in body:
                c["color"] = body["color"]
            if "icon" in body:
                c["icon"] = body["icon"]
            if "parentId" in body:
                if body["parentId"] == cid or any(x["id"] == body["parentId"] for x in self.lib._descendants(cid)):
                    raise HTTPException(400, "不能移动到自己的子分类")
                c["parentId"] = body["parentId"]
            self.lib.emit("library_changed", {})
            return c

        @api.delete("/api/categories/{cid}")
        async def delete_category(cid: str, delete_sounds: bool = False):
            self.lib.remove_category(cid, delete_sounds)
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/select")
        async def select(request: Request):
            body = await request.json()
            if "categoryId" in body:
                self.lib.data["selected_category"] = body["categoryId"]
            if "soundId" in body:
                self.lib.data["selected_sound"] = body["soundId"]
            self._broadcast("selection", body)
            return {"ok": True}

        @api.post("/api/sounds")
        async def add_sounds(request: Request):
            body = await request.json()
            paths = body.get("paths") or []
            cat = body.get("categoryId") or self.lib.data.get("selected_category")
            added = []
            skipped = []
            for p in paths:
                p = str(p).strip().strip('"')
                if not Path(p).is_file():
                    skipped.append(p)
                    logs.warn("添加声音：文件不存在，已跳过 %s", p)
                    continue
                info = await asyncio.to_thread(self._probe, p)
                s = self.lib.add_sound(p, cat, title=Path(p).stem, duration_ms=info.get("duration_ms"), artist=info.get("artist"))
                s["missing"] = False
                added.append(s)
            self.lib.emit("library_changed", {"added": len(added)})
            logs.info("添加声音：成功 %d，跳过 %d", len(added), len(skipped))
            return {"added": added, "skipped": skipped}

        @api.patch("/api/sounds/{sid}")
        async def patch_sound(sid: str, request: Request):
            body = await request.json()
            s = self.lib.sound(sid)
            if not s:
                raise HTTPException(404)
            if "title" in body:
                try:
                    await asyncio.to_thread(self.lib.rename_sound, sid, body["title"], body.get("syncFile", True))
                except Exception as exc:
                    raise HTTPException(400, str(exc))
            if "categoryId" in body or "index" in body:
                self.lib.move_sound(sid, body.get("categoryId", s.get("categoryId")), body.get("index"))
            if "favorite" in body:
                s["favorite"] = bool(body["favorite"])
            if "hotkey" in body:
                _check_hotkey(body["hotkey"])
                self.lib.set_hotkey(sid, body["hotkey"])
                if self.hotkeys:
                    self.hotkeys.rebuild()
            if "artist" in body:
                s["artist"] = body["artist"]
            self.lib.set_sound_fields(sid, body)
            self.lib.emit("sound_updated", {"sound": s})
            return s

        @api.post("/api/sounds/{sid}/replace")
        async def replace_sound(sid: str, request: Request):
            """只换源文件：保留 id / 热键 / 热栏 / 播放统计 / 标签。同扩展名覆盖原路径；不同扩展名以原文件名另存新扩展名并移除旧文件。"""
            body = await request.json()
            s = self.lib.sound(sid)
            if not s:
                raise HTTPException(404)
            src = Path(str(body.get("path", "")).strip().strip('"'))
            if not src.is_file():
                raise HTTPException(400, f"新音频文件不存在：{src}")
            old = Path(s["path"])
            if os.path.normcase(str(src)) == os.path.normcase(str(old)):
                return {"ok": True, "filename": old.name, "unchanged": True}

            def _replace() -> dict:
                self.engine.forget_sounds([sid])  # 停止播放、清队列项与响度 / 波形缓存
                if src.suffix.lower() == old.suffix.lower() and old.exists():
                    target = old
                else:
                    target = old.with_name(old.stem + src.suffix.lower()) if old.exists() else src
                if target != src:
                    if target.exists():
                        try:
                            from send2trash import send2trash  # type: ignore

                            send2trash(str(target))
                        except Exception:
                            target.unlink(missing_ok=True)
                    shutil.copy2(src, target)
                if old.exists() and target != old:
                    try:
                        from send2trash import send2trash  # type: ignore

                        send2trash(str(old))
                    except Exception as exc:
                        logs.warn("旧文件移除失败 %s: %s", old, exc)
                s["path"] = str(target)
                s["missing"] = False
                from .library import VIDEO_EXTS

                s["isVideo"] = target.suffix.lower() in VIDEO_EXTS
                info = self._probe(str(target))
                s["durationMs"] = info.get("duration_ms") or s.get("durationMs")
                logs.info("替换音频 %s -> %s", old, target)
                return {"filename": target.name}

            r = await asyncio.to_thread(_replace)
            self.lib.save()
            self.lib.emit("library_changed", {"replaced": sid})
            return {"ok": True, **r}

        @api.post("/api/sounds/{sid}/preview")
        async def preview_sound(sid: str, request: Request):
            body = await request.json() if await request.body() else {}
            s = self.lib.sound(sid)
            if not s:
                raise HTTPException(404)
            await asyncio.to_thread(self.engine.preview, s, float(body.get("seconds", 3.0)))
            return {"ok": True}

        @api.post("/api/sounds/{sid}/queue")
        async def queue_sound(sid: str, request: Request):
            body = await request.json() if await request.body() else {}
            return self.engine.queue_add(sid, bool(body.get("next")), body.get("mode"))

        @api.get("/api/sounds/{sid}/waveform")
        async def mini_waveform(sid: str, points: int = 80):
            s = self.lib.sound(sid)
            if not s or not Path(s["path"]).exists():
                raise HTTPException(404)
            return await asyncio.to_thread(self.engine.waveform, s["path"], max(16, min(300, points)))

        @api.post("/api/preview/stop")
        async def preview_stop():
            self.engine.preview_stop()
            return {"ok": True}

        @api.delete("/api/queue/{sid}")
        async def queue_remove(sid: str):
            return self.engine.queue_remove(sid)

        @api.get("/api/queue")
        async def queue_state():
            return self.engine.queue_state()

        @api.post("/api/queue/clear")
        async def queue_clear():
            return self.engine.queue_clear()

        @api.post("/api/player/stop_all")
        async def player_stop_all():
            self.engine.stop_all()
            return {"ok": True}

        @api.post("/api/overlay")
        async def overlay_toggle(request: Request):
            if self.overlay:
                await asyncio.to_thread(self.overlay.toggle)
            return {"visible": bool(self.overlay and self.overlay.visible)}

        @api.post("/api/overlay/hide")
        async def overlay_hide(request: Request):
            if self.overlay:
                await asyncio.to_thread(self.overlay.hide)
            return {"visible": False}

        @api.post("/api/overlay/resize")
        async def overlay_resize(request: Request):
            body = await request.json()
            if self.overlay:
                await asyncio.to_thread(self.overlay.resize, body.get("width"), body.get("height"))
            return {"ok": True}

        @api.post("/api/overlay/topmost")
        async def overlay_topmost(request: Request):
            body = await request.json() if await request.body() else {}
            if self.overlay:
                await asyncio.to_thread(self.overlay.set_topmost, bool(body.get("on")))
            return {"topmost": bool(self.overlay and self.overlay._topmost)}

        @api.post("/api/editor/slice")
        async def editor_slice(request: Request):
            body = await request.json()
            try:
                r = await asyncio.to_thread(self.engine.slice_to_sound, body["path"], float(body["start"]), float(body["end"]), body.get("title"), body.get("format", "wav"), body.get("categoryId"))
            except Exception as exc:
                raise HTTPException(400, str(exc))
            self.lib.emit("library_changed", {"added": 1})
            return r

        # ---------- 任务流 / 统计 / 配置 ----------
        @api.get("/api/workflows")
        async def workflows():
            return self.lib.workflows()

        @api.post("/api/workflows")
        async def workflow_save(request: Request):
            try:
                wf = self.lib.workflow_save(await request.json())
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            self.lib.emit("library_changed", {})
            return wf

        @api.delete("/api/workflows/{wid}")
        async def workflow_delete(wid: str):
            self.lib.workflow_delete(wid)
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/workflows/{wid}/run")
        async def workflow_run(wid: str):
            try:
                return await asyncio.to_thread(self.engine.workflow_run, wid)
            except ValueError as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/workflows/stop")
        async def workflow_stop():
            self.engine.workflow_stop()
            return {"ok": True}

        @api.get("/api/stats")
        async def stats():
            return self.lib.stats()

        # ---------- 播放历史明细 ----------
        @api.get("/api/history")
        async def history(limit: int = Query(500, ge=1, le=2000)):
            return {"items": self.lib.history_detail(limit)}

        # ---------- 批量标签 ----------
        @api.post("/api/sounds/tags")
        async def sounds_tags(request: Request):
            body = await request.json()
            ids = [str(i) for i in (body.get("ids") or []) if i]
            tags = body.get("tags") or []
            mode = body.get("mode") or "set"
            if mode not in ("add", "set", "remove"):
                raise HTTPException(400, "标签模式无效")
            n = self.lib.batch_set_tags(ids, tags, mode)
            self.lib.emit("library_changed", {})
            return {"updated": n}

        # ---------- 分类排序 ----------
        @api.post("/api/categories/reorder")
        async def categories_reorder(request: Request):
            body = await request.json()
            self.lib.reorder_categories([str(i) for i in (body.get("ids") or [])])
            self.lib.emit("library_changed", {})
            return {"ok": True}

        # ---------- 收藏夹分组 ----------
        @api.get("/api/groups")
        async def groups_list():
            return self.lib.fav_groups()

        @api.post("/api/groups")
        async def group_save(request: Request):
            body = await request.json()
            g = self.lib.group_save(body.get("name") or "收藏分组", body.get("color") or "#f5a524", body.get("id"))
            self.lib.emit("library_changed", {})
            return g

        @api.delete("/api/groups/{gid}")
        async def group_delete(gid: str):
            self.lib.group_delete(gid)
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/groups/{gid}/toggle")
        async def group_toggle(gid: str, request: Request):
            body = await request.json()
            on = self.lib.group_toggle_sound(gid, str(body.get("soundId") or ""))
            self.lib.emit("library_changed", {})
            return {"on": on}

        @api.get("/api/config/export")
        async def config_export():
            return self.lib.export_config()

        @api.post("/api/config/import")
        async def config_import(request: Request):
            body = await request.json()
            try:
                r = self.lib.import_config(body)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            self.lib.ensure_py()
            self.lib.save()
            if self.hotkeys:
                self.hotkeys.rebuild()
            self.lib.emit("library_changed", {})
            return r

        @api.post("/api/config/write")
        async def config_write(request: Request):
            body = await request.json()
            p = Path(body.get("path", ""))
            if p.suffix.lower() != ".json":
                raise HTTPException(400, "文件名需以 .json 结尾")
            p.write_text(json.dumps(body.get("data"), ensure_ascii=False, indent=2), encoding="utf-8")
            return {"ok": True, "path": str(p)}

        # ---------- 声音包（.sdpack = zip：音频 + meta.json）----------
        @api.post("/api/packs/export")
        async def pack_export(request: Request):
            """导出一个或多个声音为 .sdpack：源音频 + 标题 / 热键 / 热栏 / 标签 / 收藏 / 分类名 / 音量。"""
            body = await request.json()
            ids = [str(i) for i in (body.get("ids") or []) if i]
            out = Path(str(body.get("path", "")).strip().strip('"'))
            if not ids or not out.parent.is_dir():
                raise HTTPException(400, "未选择声音或保存位置无效")
            if out.suffix.lower() != ".sdpack":
                out = out.with_suffix(".sdpack")

            def _export() -> dict:
                import zipfile

                items, names = [], {}
                for sid in ids:
                    s = self.lib.sound(sid)
                    if not s or not Path(s["path"]).is_file():
                        continue
                    ext = Path(s["path"]).suffix.lower() or ".wav"
                    safe = re.sub(r'[\\/:*?"<>|]+', "_", s["title"]).strip() or "sound"
                    name, i = f"{safe}{ext}", 2
                    while name.lower() in names:
                        name = f"{safe} ({i}){ext}"
                        i += 1
                    names[name.lower()] = sid
                    cat = next((c for c in self.lib.categories() if c["id"] == s.get("categoryId")), None)
                    items.append({
                        "file": name, "title": s["title"], "hotkey": s.get("hotkey"), "tags": s.get("tags") or [], "favorite": bool(s.get("favorite")),
                        "volume": s.get("volume"), "playMode": s.get("playMode"), "category": cat["name"] if cat else None, "playCount": s.get("playCount", 0),
                        "hotbar": any(sid in pg for pg in self.lib.data["hotbar"]["pages"]), "hotbarColor": self.lib.data["hotbar"]["colors"].get(sid),
                    })
                if not items:
                    raise ValueError("所选声音的源文件都不存在，无法导出")
                out.unlink(missing_ok=True)
                with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                    for it in items:
                        z.write(self.lib.sound(names[it["file"].lower()])["path"], "audio/" + it["file"])
                    z.writestr("meta.json", json.dumps({"format": "sdpack", "version": 1, "exportedAt": int(time.time() * 1000), "items": items}, ensure_ascii=False, indent=2))
                logs.info("导出声音包 %s（%d 个声音）", out, len(items))
                return {"path": str(out), "count": len(items)}

            try:
                return await asyncio.to_thread(_export)
            except ValueError as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/packs/import")
        async def pack_import(request: Request):
            """导入 .sdpack：音频复制到数据目录 imports\\<包名>\\，按 meta 恢复热键 / 热栏 / 标签 / 分类。"""
            body = await request.json()
            src = Path(str(body.get("path", "")).strip().strip('"'))
            if not src.is_file() or src.suffix.lower() != ".sdpack":
                raise HTTPException(400, "请选择 .sdpack 文件")

            def _import() -> dict:
                import zipfile

                dest = self.lib.data_dir / "imports" / re.sub(r'[\\/:*?"<>|]+', "_", src.stem)
                dest.mkdir(parents=True, exist_ok=True)
                added, hotkeys = 0, 0
                with zipfile.ZipFile(src) as z:
                    meta = json.loads(z.read("meta.json").decode("utf-8"))
                    for it in meta.get("items", []):
                        data = z.read("audio/" + it["file"])
                        target = dest / Path(it["file"]).name
                        target.write_bytes(data)
                        cat_id = None
                        if it.get("category"):
                            cat = next((c for c in self.lib.categories() if c["name"] == it["category"]), None)
                            cat_id = cat["id"] if cat else self.lib.add_category(it["category"])["id"]
                        s = self.lib.add_sound(str(target), cat_id, title=it.get("title") or target.stem)
                        s["tags"] = list(it.get("tags") or [])
                        s["favorite"] = bool(it.get("favorite"))
                        if it.get("volume") is not None:
                            s["volume"] = it["volume"]
                        if it.get("playMode"):
                            s["playMode"] = it["playMode"]
                        if it.get("hotkey"):
                            try:
                                self.lib.set_hotkey(s["id"], it["hotkey"])
                                hotkeys += 1
                            except Exception as exc:
                                logs.warn("声音包热键恢复失败 %s: %s", it.get("title"), exc)
                        if it.get("hotbar"):
                            self.lib.hotbar_add(s["id"])
                            if it.get("hotbarColor"):
                                self.lib.hotbar_set_color(s["id"], it["hotbarColor"])
                        self.lib.ensure_py()
                        added += 1
                self.lib.save()
                if self.hotkeys:
                    self.hotkeys.rebuild()
                logs.info("导入声音包 %s：新增 %d 个声音，%d 个热键", src.name, added, hotkeys)
                return {"added": added, "hotkeys": hotkeys, "dir": str(dest)}

            try:
                r = await asyncio.to_thread(_import)
            except Exception as exc:
                logs.error("导入声音包失败 " + str(src), exc)
                raise HTTPException(400, f"导入失败：{exc}")
            self.lib.emit("library_changed", {"added": r["added"]})
            return r

        @api.post("/api/config/read")
        async def config_read(request: Request):
            body = await request.json()
            p = Path(body.get("path", ""))
            if not p.is_file():
                raise HTTPException(404, "文件不存在")
            payload = json.loads(p.read_text(encoding="utf-8"))
            try:
                r = self.lib.import_config(payload)
            except ValueError as exc:
                raise HTTPException(400, str(exc))
            self.lib.ensure_py()
            self.lib.save()
            if self.hotkeys:
                self.hotkeys.rebuild()
            self.lib.emit("library_changed", {})
            return r

        # ---------- 音效库市场（Freesound） ----------
        @api.get("/api/market/search")
        async def market_search(q: str = Query(...), page: int = 1):
            key = (self.lib.settings.get("market") or {}).get("freesound_key") or ""
            if not key:
                raise HTTPException(400, "请先在设置中填写 Freesound API Key（freesound.org/apiv2/apply 免费申请）")
            import urllib.parse
            import urllib.request

            url = f"https://freesound.org/apiv2/search/text/?query={urllib.parse.quote(q)}&page={page}&page_size=20&fields=id,name,user(username),duration,license,previews,url&token={key}"
            try:
                with urllib.request.urlopen(url, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                raise HTTPException(502, f"Freesound 请求失败：{exc}")
            return {"results": [{"id": r["id"], "name": r.get("name"), "user": (r.get("user") or {}).get("username"), "duration": round(r.get("duration") or 0, 1), "license": r.get("license"), "preview": (r.get("previews") or {}).get("preview-hq-mp3") or (r.get("previews") or {}).get("preview-lq-mp3"), "url": r.get("url")} for r in data.get("results", [])]}

        @api.post("/api/market/download")
        async def market_download(request: Request):
            body = await request.json()
            key = (self.lib.settings.get("market") or {}).get("freesound_key") or ""
            if not key:
                raise HTTPException(400, "缺少 Freesound API Key")
            import urllib.request

            with urllib.request.urlopen(f"https://freesound.org/apiv2/sounds/{int(body['id'])}/?fields=name,previews,license,url&token={key}", timeout=15) as resp:
                info = json.loads(resp.read().decode("utf-8"))
            prev = (info.get("previews") or {}).get("preview-hq-mp3")
            if not prev:
                raise HTTPException(404, "该音效没有可下载的预览")
            out_dir = Path(self.lib.settings.get("recorder", {}).get("dir") or (self.lib.data_dir / "recordings")) / "freesound"
            out_dir.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r'[\\/:*?"<>|]+', "_", info.get("name") or f"freesound-{body['id']}").strip() or "sound"
            out = out_dir / f"{safe}-{body['id']}.mp3"
            urllib.request.urlretrieve(prev, str(out))
            dur = self._probe(str(out)).get("duration_ms")
            sound = self.lib.add_sound(str(out), self.lib.data.get("selected_category"), title=safe, duration_ms=dur, artist="Freesound / CC", source="freesound")
            sound["tags"] = ["freesound"]
            self.lib.save()
            self.lib.emit("library_changed", {"added": 1})
            return {"ok": True, "title": sound["title"], "path": str(out), "license": info.get("license")}

        # ---------- UwUpad 音效市场（公开社区，无需 Key；后端代理取流，绕开浏览器跨域与直链防盗链） ----------
        UWUPAD_BASE = "https://uwupad.me"

        def _uwu_headers() -> dict:
            return {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                "Referer": "https://uwupad.me/",
                "Accept": "application/json",
                "X-Requested-With": "XMLHttpRequest",
            }

        def _uwu_normalize(r: dict) -> dict:
            owner = r.get("owner") or {}
            return {
                "id": r.get("id"),
                "name": r.get("title") or "",
                "user": owner.get("username") or "",
                "duration": round(float(r.get("duration") or 0), 1),
                "likes": r.get("likes") or 0,
                "downloads": r.get("downloads") or 0,
                "tags": [t.get("name") for t in (r.get("tags") or []) if t.get("name")],
                "extension": r.get("extension") or "mp3",
            }

        @api.get("/api/uwupad/search")
        async def uwupad_search(q: str = ""):
            import urllib.request, urllib.parse
            path = "/api/search" if q.strip() else "/api/sounds/"
            url = f"{UWUPAD_BASE}{path}"
            if q.strip():
                url += f"?query={urllib.parse.quote(q.strip())}"
            try:
                req = urllib.request.Request(url, headers=_uwu_headers())
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
            except Exception as exc:
                raise HTTPException(502, f"UwUpad 请求失败：{exc}")
            items = data if isinstance(data, list) else data.get("results", [])
            return {"results": [_uwu_normalize(r) for r in items]}

        def _uwu_cdn_bytes(sid) -> tuple[bytes, str]:
            """取 UwUpad 声音的 CDN 音频字节与扩展名；禁用自动重定向，手动取直链后二次带头取流。"""
            import urllib.request, urllib.error
            class _NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, *args, **kwargs):
                    return None
            opener = urllib.request.build_opener(_NoRedirect)
            try:
                try:
                    opener.open(urllib.request.Request(f"{UWUPAD_BASE}/download/{sid}", headers=_uwu_headers()), timeout=15)
                    raise HTTPException(502, "UwUpad 下载端点未返回重定向")
                except urllib.error.HTTPError as exc:
                    location = exc.headers.get("Location")
                    if not location:
                        raise HTTPException(502, "UwUpad 下载端点未返回直链")
                req = urllib.request.Request(location, headers={**_uwu_headers(), "Referer": "https://uwupad.me/", "Accept": "audio/*"})
                with urllib.request.urlopen(req, timeout=30) as resp:
                    ctype = resp.headers.get("Content-Type", "audio/mpeg")
                    return resp.read(), ctype
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(502, f"UwUpad 取流失败：{exc}")

        @api.get("/api/uwupad/preview/{sid}")
        async def uwupad_preview(sid):
            # 试听代理：后端取流后回传浏览器，规避跨域与防盗链；不入库
            data, ctype = await asyncio.to_thread(_uwu_cdn_bytes, sid)
            if not data or len(data) < 1000:
                raise HTTPException(502, "试听内容过小或已损坏")
            return Response(content=data, media_type=ctype or "audio/mpeg",
                            headers={"Cache-Control": "no-store"})

        @api.post("/api/uwupad/download")
        async def uwupad_download(request: Request):
            body = await request.json()
            sid = body.get("id")
            if sid is None:
                raise HTTPException(400, "缺少声音 id")
            ext = (body.get("extension") or "mp3").lower().strip(".") or "mp3"
            out_dir = Path(self.lib.settings.get("recorder", {}).get("dir") or (self.lib.data_dir / "recordings")) / "uwupad"
            out_dir.mkdir(parents=True, exist_ok=True)
            safe = re.sub(r'[\\/:*?"<>|]+', "_", str(body.get("name") or f"uwupad-{sid}")).strip() or "sound"
            out = out_dir / f"{safe}-{sid}.{ext}"
            try:
                data, _ctype = await asyncio.to_thread(_uwu_cdn_bytes, sid)
            except HTTPException:
                raise
            except Exception as exc:
                raise HTTPException(502, f"UwUpad 下载失败：{exc}")
            if not data or len(data) < 1000:
                raise HTTPException(502, "下载内容过小或已损坏")
            out.write_bytes(data)
            dur = self._probe(str(out)).get("duration_ms")
            sound = self.lib.add_sound(str(out), self.lib.data.get("selected_category"), title=safe, duration_ms=dur, artist="UwUpad", source="uwupad")
            sound["tags"] = ["uwupad"]
            self.lib.save()
            self.lib.emit("library_changed", {"added": 1})
            return {"ok": True, "title": sound["title"], "path": str(out)}

        def _file_locked(path: str) -> bool:
            """Windows 下尝试以读写方式打开并加字节锁；被其他程序（播放器 / 剪辑软件 / 同步盘）占用时返回 True。"""
            try:
                import msvcrt

                with open(path, "r+b") as f:
                    msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
                    msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                return False
            except Exception:
                return os.path.exists(path)

        async def _delete_sounds(ids: list[str], delete_file: bool) -> dict:
            """删除声音的统一实现：可选把源文件送回收站；正在播放/排队的立刻停止与移除；只广播一次。
            源文件被其他程序占用时跳过并返回 locked 列表，由前端提示（不静默失败）。"""
            sounds = [self.lib.sound(i) for i in ids]
            sounds = [s for s in sounds if s]
            locked: list[str] = []
            if delete_file:
                keep = []
                for s in sounds:
                    p = s["path"]
                    if os.path.exists(p) and await asyncio.to_thread(_file_locked, p):
                        locked.append(s["title"] or p)
                        logs.warn("删除跳过（文件被占用）: %s", p)
                        continue
                    try:
                        from send2trash import send2trash  # type: ignore

                        await asyncio.to_thread(send2trash, p)
                    except Exception as exc:
                        logs.warn("送回收站失败，改为直接删除 %s: %s", p, exc)
                        try:
                            Path(p).unlink(missing_ok=True)
                        except Exception as exc2:
                            logs.error("删除文件失败 " + p, exc2)
                            locked.append(s["title"] or p)
                            continue
                    keep.append(s)
                sounds = keep
            removed = self.lib.remove_sounds([s["id"] for s in sounds])
            if removed:
                self.engine.forget_sounds(removed)
                self.lib.emit("library_changed", {"removed": len(removed)})
            logs.info("删除声音：请求 %d，移除 %d，文件被占用 %d", len(ids), len(removed), len(locked))
            if locked and not removed:
                raise HTTPException(409, "文件被其他程序占用，无法删除：" + "、".join(locked[:3]) + ("…" if len(locked) > 3 else ""))
            return {"ok": True, "removed": removed, "locked": locked}

        @api.delete("/api/sounds")
        async def delete_sounds(request: Request):
            body = await request.json() if await request.body() else {}
            ids = [str(i) for i in (body.get("ids") or []) if i]
            if not ids:
                raise HTTPException(400, "ids 不能为空")
            return await _delete_sounds(ids, bool(body.get("delete_file", False)))

        @api.delete("/api/sounds/{sid}")
        async def delete_sound(sid: str, delete_file: bool = False):
            r = await _delete_sounds([sid], delete_file)
            if not r["removed"]:
                raise HTTPException(404)
            return r

        @api.post("/api/sounds/{sid}/play")
        async def play_sound(sid: str, request: Request):
            body = await request.json() if (await request.body()) else {}
            s = self.lib.sound(sid)
            if not s:
                raise HTTPException(404)
            await asyncio.to_thread(self.engine.play_sound, s, body.get("mode"), "remote")
            return {"ok": True}

        @api.post("/api/sounds/{sid}/reveal")
        async def reveal(sid: str):
            s = self.lib.sound(sid)
            if not s:
                raise HTTPException(404)
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(s['path'])}"])
            return {"ok": True}

        @api.post("/api/player/{action}")
        async def player(action: str, request: Request):
            body = await request.json() if await request.body() else {}
            if action == "pause":
                await asyncio.to_thread(self.engine.pause)
            elif action == "resume":
                await asyncio.to_thread(self.engine.resume)
            elif action == "seek":
                await asyncio.to_thread(self.engine.seek, float(body.get("ms", 0)))
            elif action == "jump":
                await asyncio.to_thread(self.engine.jump, float(body.get("ms", 0)))
            elif action == "volume":
                await asyncio.to_thread(self.engine.set_speaker_volume, float(body.get("value", 1)))
            elif action == "mic_volume":
                await asyncio.to_thread(self.engine.set_mic_volume, float(body.get("value", 1)))
            elif action == "mic_mute":
                await asyncio.to_thread(self.engine.set_user_mic_muted, bool(body.get("value", True)))
            elif action == "mode":
                self.lib.settings["play_mode"] = body.get("mode", "both")
            elif action == "repeat":
                self.lib.settings["repeat"] = bool(body.get("value"))
            elif action == "continue":
                self.lib.settings["continue_playback"] = bool(body.get("value"))
            elif action == "play_index":
                await asyncio.to_thread(self.engine.play_index, int(body.get("index", 1)))
            else:
                await asyncio.to_thread(self.handle_action, action)
            self._broadcast("state", self.engine.state())
            return self.engine.state()

        # ---------- 文件夹库 ----------
        @api.get("/api/folders/preview")
        async def folder_preview(path: str = Query(...)):
            p = Path(path)
            if not p.is_dir():
                raise HTTPException(400, "路径不存在")
            from .library import AUDIO_EXTS

            files = [f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in AUDIO_EXTS]
            subdirs = sorted({str(f.parent.relative_to(p)) for f in files if f.parent != p})
            total = 0.0
            for f in files[:400]:
                d = media.probe_duration(str(f)) if f.suffix.lower() not in media.NATIVE_EXTS else None
                if d is None:
                    try:
                        d = (self.engine.bass.probe(str(f)) or {}).get("duration")
                    except Exception:
                        d = None
                total += d or 0
            return {"path": str(p), "files": len(files), "subdirs": subdirs[:50], "totalDurationMs": total * 1000, "totalLabel": fmt_duration(total * 1000)}

        @api.post("/api/folders")
        async def add_folder(request: Request):
            body = await request.json()
            try:
                f = self.lib.add_folder(body["path"], body.get("recursive", True), body.get("categoryId"), body.get("name"))
            except Exception as exc:
                raise HTTPException(400, str(exc))
            stats = await asyncio.to_thread(self._scan, f)
            self.lib.emit("library_changed", {"scan": stats})
            return {"folder": f, "stats": stats}

        @api.post("/api/folders/{fid}/scan")
        async def scan_folder(fid: str):
            f = next((x for x in self.lib.folders() if x["id"] == fid), None)
            if not f:
                raise HTTPException(404)
            stats = await asyncio.to_thread(self._scan, f)
            self.lib.emit("library_changed", {"scan": stats})
            return stats

        @api.delete("/api/folders/{fid}")
        async def delete_folder(fid: str, remove_category: bool = False):
            self.lib.remove_folder(fid, remove_category)
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/scan/all")
        async def scan_all():
            stats = {"added": 0, "removed": 0, "updated": 0, "total": 0}
            for f in self.lib.folders():
                s = await asyncio.to_thread(self._scan, f)
                for k in stats:
                    stats[k] += s.get(k, 0)
            self.lib.emit("library_changed", {"scan": stats})
            return stats

        # ---------- 录音 / TTS / 热键 ----------
        @api.get("/api/recording")
        async def recording():
            return self.engine.recording_state()

        @api.post("/api/recording/start")
        async def rec_start(request: Request):
            body = await request.json() if await request.body() else {}
            try:
                return await asyncio.to_thread(self.engine.start_recording, body.get("source", "speakers"))
            except Exception as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/recording/stop")
        async def rec_stop(request: Request):
            body = await request.json() if await request.body() else {}
            r = await asyncio.to_thread(self.engine.stop_recording, bool(body.get("discard")))
            return r or {}

        @api.post("/api/voice/measure")
        async def voice_measure(request: Request):
            body = await request.json() if await request.body() else {}
            try:
                return await asyncio.to_thread(self.engine.measure_voice, float(body.get("seconds", 5)))
            except Exception as exc:
                raise HTTPException(400, str(exc))

        @api.get("/api/tts/voices")
        async def tts_voices():
            voices = await asyncio.to_thread(self.engine.tts_voices)
            fav = (self.lib.settings.get("tts", {}) or {}).get("favVoices") or []
            return {"voices": voices, "favorites": fav}

        @api.post("/api/tts")
        async def tts(request: Request):
            body = await request.json()
            try:
                return await asyncio.to_thread(
                    self.engine.tts_generate,
                    body.get("text", ""),
                    bool(body.get("add", True)),
                    body.get("voice") or None,
                    body.get("rate"),
                    body.get("pitch"),
                    body.get("volume"),
                )
            except Exception as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/tts/fav")
        async def tts_fav(request: Request):
            body = await request.json()
            voice = str(body.get("voice") or "").strip()
            if not voice:
                raise HTTPException(400, "缺少音色")
            tts_cfg = self.lib.settings.setdefault("tts", {})
            fav = tts_cfg.setdefault("favVoices", [])
            if voice in fav:
                fav.remove(voice)
                on = False
            else:
                fav.append(voice)
                on = True
            self.lib.save()
            return {"on": on, "favorites": fav}

        @api.post("/api/hotkeys/capture")
        async def hotkey_capture():
            res = await asyncio.to_thread(capture_next_hotkey, 10.0)
            hk = res.get("hotkey")
            return {"hotkey": hk, "label": hotkey_label(hk), "blocked": res.get("blocked", "")}

        @api.post("/api/hotkeys/toggle")
        async def hotkeys_toggle():
            return {"enabled": self.hotkeys.toggle()}

        @api.get("/api/hotkeys")
        async def hotkeys_list():
            return {"special": SPECIAL_ACTIONS, "special_hotkeys": self.lib.settings.get("special_hotkeys", {}), "enabled": self.hotkeys.enabled}

        # ---------- 编辑器 ----------
        @api.get("/api/editor/waveform")
        async def waveform(path: str = Query(...)):
            if not self._allowed_path(path):
                raise HTTPException(403)
            try:
                return await asyncio.to_thread(self.engine.waveform, path)
            except Exception as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/editor")
        async def editor(request: Request):
            body = await request.json()
            path = body.get("path", "")
            if not self._allowed_path(path):
                raise HTTPException(403)
            if body.get("op") == "overlay" and not self._allowed_path(str((body.get("args") or {}).get("path", ""))):
                raise HTTPException(403, "叠加的文件不在允许的目录内")
            try:
                return await asyncio.to_thread(self.engine.edit, path, body.get("op"), body.get("args") or {}, body.get("out_path"))
            except Exception as exc:
                raise HTTPException(400, str(exc))

        @api.post("/api/editor/snapshot")
        async def editor_snapshot(request: Request):
            """编辑前备份源文件（供「撤销」恢复）。"""
            path = (await request.json()).get("path", "")
            if not self._allowed_path(path) or not Path(path).is_file():
                raise HTTPException(403)
            bdir = Path(os.environ.get("APPDATA", str(Path.home()))) / "SoundDeck" / "editor-backups"
            bdir.mkdir(parents=True, exist_ok=True)
            bk = bdir / f"{int(time.time() * 1000)}-{Path(path).name}"
            await asyncio.to_thread(shutil.copy2, path, bk)
            for old in sorted(bdir.glob("*"), key=lambda p: p.stat().st_mtime)[:-30]:
                old.unlink(missing_ok=True)
            return {"backup": str(bk)}

        @api.post("/api/editor/restore")
        async def editor_restore(request: Request):
            body = await request.json()
            path, bk = body.get("path", ""), body.get("backup", "")
            if not self._allowed_path(path) or not self._allowed_path(bk) or not Path(bk).is_file():
                raise HTTPException(403)
            await asyncio.to_thread(shutil.copy2, bk, path)
            await asyncio.to_thread(self.engine.forget_sounds, [s["id"] for s in self.lib.data["sounds"] if s.get("path") == path])
            self.lib.emit("library_changed", {})
            return {"ok": True}

        # ---------- 热栏 ----------
        @api.post("/api/hotbar/add")
        async def hotbar_add(request: Request):
            body = await request.json()
            self.lib.hotbar_add(body["soundId"], int(body.get("page", 0)))
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/hotbar/remove")
        async def hotbar_remove(request: Request):
            body = await request.json()
            self.lib.hotbar_remove(body["soundId"])
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/hotbar/color")
        async def hotbar_color(request: Request):
            body = await request.json()
            self.lib.hotbar_set_color(body["soundId"], body.get("color"))
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/hotbar/hotkey")
        async def hotbar_hotkey(request: Request):
            body = await request.json()
            _check_hotkey(body.get("hotkey"))
            self.lib.hotbar_set_hotkey(body["soundId"], body.get("hotkey"))
            if self.hotkeys:
                self.hotkeys.rebuild()
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.post("/api/hotbar/pages")
        async def hotbar_pages(request: Request):
            body = await request.json()
            self.lib.data["hotbar"]["pages"] = body.get("pages") or [[]]
            self.lib.emit("library_changed", {})
            return {"ok": True}

        @api.get("/api/qr")
        async def qr(text: str = Query(...)):
            import io

            import qrcode
            from fastapi.responses import Response

            img = qrcode.make(text)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return Response(content=buf.getvalue(), media_type="image/png")

        @api.get("/api/editor/file")
        async def editor_file(path: str = Query(...)):
            if not self._allowed_path(path):
                raise HTTPException(403)
            return FileResponse(path)

        @api.post("/api/autostart")
        async def autostart(request: Request):
            body = await request.json()
            from .app import autostart_set

            await asyncio.to_thread(autostart_set, bool(body.get("enabled")))
            return {"ok": True}

        # ---------- 导入导出 / 连接信息 ----------
        @api.get("/api/export")
        async def export():
            return self.lib.export()

        @api.post("/api/import/soundpad")
        async def import_soundpad():
            try:
                from .adapters_soundpad import fetch_categories

                cats = await asyncio.to_thread(fetch_categories)
            except Exception as exc:
                raise HTTPException(400, f"无法读取 Soundpad：{exc}")
            n = self.lib.import_soundpad(cats)
            self.lib.emit("library_changed", {})
            return {"imported": n}

        @api.get("/api/lan")
        async def lan_info():
            token = self.token
            channels = lan.urls_by_channel(self.port, token)
            usb_info = usb.status(self.port, token)
            addresses = [(c["channel"], c["url"].split("://", 1)[-1].split("/")[0]) for c in channels]
            return {
                "channels": channels,
                "addresses": addresses,
                "urls": [c["url"] for c in channels],
                "token": token,
                "port": self.port,
                "usb": usb_info,
                "usb_bridge_url": usb_info["bridge_url"],
                "qr": channels[0]["url"] if channels else "",
            }

        @api.get("/api/usb/status")
        async def usb_status():
            return usb.status(self.port, self.token)

        @api.post("/api/usb/reverse")
        async def usb_reverse():
            ok, msg, _ = await asyncio.to_thread(usb.ensure_reverse, self.port)
            if not ok:
                # 枚举有延迟 / offline 时再重试一轮
                ok, msg, _ = await asyncio.to_thread(usb.reverse_with_retry, self.port, 2, 1.0)
            return {"ok": ok, "message": msg}

        @api.post("/api/usb/install")
        async def usb_install():
            ok, msg = await asyncio.to_thread(usb.install_adb)
            return {"ok": ok, "message": msg}

        @api.post("/api/usb/repair")
        async def usb_repair():
            ok, msg = await asyncio.to_thread(usb.repair_recognition)
            return {"ok": ok, "message": msg}

        def _dir_size(path: Path) -> int:
            total = 0
            try:
                for f in path.rglob("*"):
                    if f.is_file():
                        try:
                            total += f.stat().st_size
                        except OSError:
                            pass
            except OSError:
                pass
            return total

        def _cache_integrity() -> dict:
            """扫描转码缓存：损坏 / 残缺文件（过小或不可读）清单与数量。"""
            d = media.cache_dir()
            corrupt: list[str] = []
            try:
                files = [f for f in d.iterdir() if f.is_file() and f.suffix == ".opus"]
            except OSError:
                files = []
            for f in files:
                try:
                    if f.stat().st_size < 1000:
                        corrupt.append(f.name)
                except OSError:
                    corrupt.append(f.name)
            return {"corruptCount": len(corrupt), "corrupt": corrupt[:20]}

        @api.get("/api/cache/status")
        async def cache_status():
            cache_dir = media.cache_dir()
            backups = self.lib.backup_dir
            stats = media.cache_stats()
            missing = [s["id"] for s in self.lib.all_sounds() if s.get("missing") or not Path(s["path"]).exists()]
            integrity = _cache_integrity()
            return {
                "cacheBytes": _dir_size(cache_dir),
                "backupBytes": _dir_size(backups),
                "cacheFiles": len([f for f in cache_dir.iterdir() if f.is_file()]) if cache_dir.exists() else 0,
                "backupFiles": len([f for f in backups.iterdir() if f.is_file()]) if backups.exists() else 0,
                "cacheHits": stats["hits"],
                "cacheMisses": stats["misses"],
                "hitRate": round(stats["hits"] / (stats["hits"] + stats["misses"]) * 100, 1) if (stats["hits"] + stats["misses"]) else None,
                "missingCount": len(missing),
                "lastCheck": self._last_cache_check,
                **integrity,
            }

        @api.post("/api/cache/check")
        async def cache_check():
            """自检：重新核对库内声音文件是否存在并回写 missing 标记；顺带列出损坏缓存。"""
            missing: list[dict] = []
            for s in self.lib.all_sounds():
                exists = Path(s["path"]).exists()
                s["missing"] = not exists
                if not exists:
                    missing.append({"id": s["id"], "title": s["title"], "path": s["path"]})
            self.lib.save()
            self._last_cache_check = time.time()
            integrity = _cache_integrity()
            return {"missing": missing, "missingCount": len(missing), "lastCheck": self._last_cache_check, **integrity}

        @api.post("/api/cache/cleanup")
        async def cache_cleanup():
            result = await asyncio.to_thread(media.cleanup_cache)
            # 备份仅保留最近 10 份，其余删除（保留当日与可恢复副本）
            removed_backups = 0
            try:
                backups = sorted(self.lib.backup_dir.glob("library-*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
                for old in backups[10:]:
                    try:
                        old.unlink()
                        removed_backups += 1
                    except OSError:
                        pass
            except OSError:
                pass
            return {"ok": True, "cache": result, "removedBackups": removed_backups}


        @api.get("/api/update/check")
        async def update_check(request: Request, force: int = 0):
            return await asyncio.to_thread(self._check_update, bool(force))

    def _check_update(self, force: bool = False) -> dict:
        """比对 GitHub 最新 Release；结果缓存 6 小时，网络失败静默返回 unknown。"""
        now = time.time()
        if not force and self._update_cache and now - self._update_cache[0] < 6 * 3600:
            return self._update_cache[1]
        res = {"latest": __version__, "current": __version__, "update": False, "url": RELEASE_URL, "status": "unknown"}
        try:
            import urllib.request

            req = urllib.request.Request(
                "https://api.github.com/repos/zlwzk/sounddeck/releases/latest",
                headers={"User-Agent": f"SoundDeck/{__version__}", "Accept": "application/vnd.github+json"},
            )
            with urllib.request.urlopen(req, timeout=6) as r:
                data = json.loads(r.read().decode("utf-8"))
            latest = (data.get("tag_name") or "").lstrip("v")
            res.update(latest=latest or __version__, url=data.get("html_url") or RELEASE_URL, status="ok")
            res["update"] = _ver_tuple(latest) > _ver_tuple(__version__) if latest else False
            res.update(parse_release_assets(data.get("assets")))
        except Exception as exc:  # 无网络 / 被墙 / 超时：不打扰用户
            res["error"] = str(exc)[:200]
        self._update_cache = (now, res)
        return res

    def _allowed_path(self, p: str) -> bool:
        return Path(p).is_file() and Path(p).suffix.lower() in {".wav", ".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wma"}

    def _probe(self, path: str) -> dict:
        ext = Path(path).suffix.lower()
        if ext in media.NATIVE_EXTS:
            try:
                info = self.engine.bass.probe(path) or {}
                return {"duration_ms": (info.get("duration") or 0) * 1000, "artist": (info.get("tags") or {}).get("artist")}
            except Exception:
                pass
        d = media.probe_duration(path)
        return {"duration_ms": (d or 0) * 1000, "artist": None}

    def _scan(self, folder: dict) -> dict:
        return self.lib.scan_folder(folder, self._probe)

    # ---------- Soundpad 兼容命名管道 ----------
    def _compat_pipe_server(self) -> None:
        """兼容 Soundpad 官方管道名 sp_remote_control：仅当真正的 Soundpad 未在运行（管道不存在）时才接管，
        这样 Stream Deck / CompanionDeck 等针对 Soundpad 的工具无需修改即可控制 SoundDeck。"""
        if os.name != "nt":
            return
        import ctypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        while True:
            h = k32.CreateFileW(r"\\.\pipe\sp_remote_control", 0xC0000000, 0, None, 3, 0, None)
            if h != ctypes.c_void_p(-1).value:  # 已有 Soundpad 在用
                k32.CloseHandle(h)
                time.sleep(10)
                continue
            self._pipe_server("sp_remote_control")
            time.sleep(2)

    def _pipe_server(self, name: str = PIPE_NAME) -> None:
        if os.name != "nt":
            return
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        PIPE_ACCESS_DUPLEX, PIPE_TYPE_BYTE, PIPE_WAIT = 0x3, 0x0, 0
        INVALID = ctypes.c_void_p(-1).value
        while True:
            h = k32.CreateNamedPipeW(f"\\\\.\\pipe\\{name}", PIPE_ACCESS_DUPLEX, PIPE_TYPE_BYTE, 1, 65536, 65536, 0, None)
            if h == INVALID:
                time.sleep(1)
                continue
            if not k32.ConnectNamedPipe(h, None):
                k32.CloseHandle(h)
                continue
            try:
                buf = ctypes.create_string_buffer(65536)
                n = wintypes.DWORD(0)
                if k32.ReadFile(h, buf, 65536, ctypes.byref(n), None) and n.value:
                    cmd = buf.raw[: n.value].decode("utf-8", "replace").strip("\x00\n\r ")
                    resp = self.rc_command(cmd) + "\r\n"
                    out = ctypes.create_string_buffer(resp.encode("utf-8"))
                    w = wintypes.DWORD(0)
                    k32.WriteFile(h, out, len(resp.encode("utf-8")), ctypes.byref(w), None)
                k32.FlushFileBuffers(h)
            finally:
                k32.DisconnectNamedPipe(h)
                k32.CloseHandle(h)

    def rc_command(self, cmd: str) -> str:
        """与 Soundpad Remote Control 同名同参的命令集。"""
        m = re.match(r"^(\w+)\s*(?:\((.*)\))?\s*$", cmd or "")
        if not m:
            return "R-400: Bad request."
        name, args_s = m.group(1), m.group(2) or ""
        args = [a.strip() for a in args_s.split(",")] if args_s.strip() else []

        def b(i, default=True):
            if i < len(args):
                return args[i].lower() in ("1", "true", "yes")
            return default

        def i_(i, default=0):
            try:
                return int(args[i]) if i < len(args) else default
            except ValueError:
                return default

        e, lib = self.engine, self.lib
        try:
            if name == "IsAlive":
                return "R-200: 1"
            if name == "ShowWindow":
                cb = getattr(self, "show_window", None)
                if cb:
                    cb()
                return "R-200"
            if name == "DoPlaySound":
                sounds = lib.all_sounds()
                idx = i_(0, 1) - 1
                if 0 <= idx < len(sounds):
                    mode = _mode(b(1), b(2))
                    e.play_sound(sounds[idx], mode, "remote")
                    return "R-200"
                return "R-404: Sound not found."
            if name == "DoPlaySoundFromCategory":
                cat = i_(0, -1)
                pos = i_(1, 1) - 1
                cid = lib.data.get("selected_category") if cat < 0 else lib.categories()[cat]["id"] if cat < len(lib.categories()) else None
                items = lib.sounds_in_category(cid) if cid else []
                if 0 <= pos < len(items):
                    e.play_sound(items[pos], _mode(b(2), b(3)), "remote")
                    return "R-200"
                return "R-404: Sound not found."
            if name == "DoPlayPreviousSound":
                e.prev_sound(); return "R-200"
            if name == "DoPlayNextSound":
                e.next_sound(); return "R-200"
            if name == "DoStopSound":
                e.stop(); return "R-200"
            if name == "DoTogglePause":
                e.toggle_pause(); return "R-200"
            if name == "DoPlayCurrentSoundAgain":
                e.play_again(); return "R-200"
            if name == "DoJumpMs":
                e.jump(i_(0)); return "R-200"
            if name == "DoSeekMs":
                e.seek(i_(0)); return "R-200"
            if name == "DoStartRecording":
                e.start_recording(lib.settings.get("recorder", {}).get("source", "speakers")); return "R-200"
            if name == "DoStopRecording":
                e.stop_recording(); return "R-200"
            if name == "DoPlayRandomSound":
                e.play_random(None, _mode(b(0), b(1))); return "R-200"
            if name == "DoPlayRandomSoundFromCategory":
                cats = lib.categories()
                c = i_(0, 0)
                e.play_random(cats[c]["id"] if 0 <= c < len(cats) else None, _mode(b(1), b(2))); return "R-200"
            if name == "DoSelectCategory":
                cats = lib.categories()
                c = i_(0, 0)
                if 0 <= c < len(cats):
                    lib.data["selected_category"] = cats[c]["id"]
                    self._broadcast("category_selected", {"id": cats[c]["id"]})
                return "R-200"
            if name == "DoSelectNextCategory":
                self.handle_action("next_category"); return "R-200"
            if name == "DoSelectPreviousCategory":
                self.handle_action("prev_category"); return "R-200"
            if name == "GetPlayStatus":
                return "R-200: " + {"playing": "PLAYING", "paused": "PAUSED"}.get(e.status, "STOPPED")
            if name == "GetPlaybackPositionInMs":
                return f"R-200: {int(e.position_ms())}"
            if name == "GetPlaybackDurationInMs":
                return f"R-200: {int(e.duration_ms() or (e.current or {}).get('durationMs') or 0)}"
            if name == "GetTitleText":
                return "R-200: " + (("SoundDeck - " + e.current["title"]) if e.current else "SoundDeck")
            if name == "GetVolume":
                return f"R-200: {int(lib.settings.get('speaker_volume', 1) * 100)}"
            if name == "SetVolume":
                e.set_speaker_volume(i_(0) / 100.0); return "R-200"
            if name == "DoToggleMute":
                self.handle_action("mute"); return "R-200"
            if name == "IsMuted":
                return "R-200: " + ("1" if lib.settings.get("speaker_volume", 1) <= 0 else "0")
            if name == "GetSoundlist":
                xml = ["<Soundlist>"]
                for i, s in enumerate(lib.all_sounds(), 1):
                    xml.append(f"<Sound index=\"{i}\" name=\"{_x(s['title'])}\" title=\"{_x(s['title'])}\" artist=\"{_x(s.get('artist') or '')}\" duration=\"{fmt_duration(s.get('durationMs'))}\" playcount=\"{s.get('playCount', 0)}\" path=\"{_x(s['path'])}\" />")
                xml.append("</Soundlist>")
                return "R-200: " + "".join(xml)
            if name == "GetCategories":
                def cat_xml(c: dict, idx: list[int]) -> str:
                    idx[0] += 1
                    parts = [f"<Category index=\"{idx[0]}\" name=\"{_x(c['name'])}\">"]
                    for s in lib.sounds_in_category(c["id"]):
                        parts.append(f"<Sound name=\"{_x(s['title'])}\" title=\"{_x(s['title'])}\" artist=\"{_x(s.get('artist') or '')}\" duration=\"{fmt_duration(s.get('durationMs'))}\" playcount=\"{s.get('playCount', 0)}\" path=\"{_x(s['path'])}\" />")
                    for sub in c.get("children", []):
                        parts.append(cat_xml(sub, idx))
                    parts.append("</Category>")
                    return "".join(parts)

                idx = [0]
                xml = "<Categories>" + "".join(cat_xml(c, idx) for c in lib.category_tree()) + "</Categories>"
                return "R-200: " + xml
            if name == "DoAddSound":
                path = args_s.strip() if args_s else ""
                if path and Path(path).is_file():
                    lib.add_sound(path, None, title=Path(path).stem, source="import")
                    lib.emit("library_changed", {})
                    return "R-200"
                return "R-404: File not found."
            return "R-404: Command not found."
        except Exception as exc:
            return f"R-500: {exc}"


def _x(s: str) -> str:
    return (s or "").replace("&", "&amp;").replace('"', "&quot;")


def _mode(speakers: bool, mic: bool) -> str:
    if speakers and mic:
        return "both"
    if speakers:
        return "speakers"
    if mic:
        return "mic"
    return "speakers"


__version__ = "1.7.1"
