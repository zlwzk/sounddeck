"""SoundDeck 入口：单实例、崩溃日志、服务、托盘、桌面窗口、开机自启、-rc 命令行。"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import subprocess
import threading
import time
import traceback
from pathlib import Path

from . import logs

APP_NAME = "SoundDeck"
APP_DIR = Path(os.environ.get("APPDATA") or Path.home()) / "SoundDeck"
LOG_DIR = APP_DIR / "logs"
MUTEX = "Global\\SoundDeck_SingleInstance_7f3a"


def data_dir() -> Path:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    return APP_DIR


def install_crash_log() -> None:
    def hook(exc_type, exc, tb):
        with open(LOG_DIR / "crash.log", "a", encoding="utf-8") as f:
            f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
            f.write("".join(traceback.format_exception(exc_type, exc, tb)))
        if sys.stderr:
            traceback.print_exception(exc_type, exc, tb)

    sys.excepthook = hook

    def thread_hook(args):
        hook(args.exc_type, args.exc_value, args.exc_traceback)

    threading.excepthook = thread_hook
    # 原生崩溃（如 BASS 的 0xC0000005）不会走 excepthook；开启 faulthandler 把崩溃瞬间的 Python 栈写入 crash.log
    try:
        import faulthandler

        faulthandler.enable(file=open(LOG_DIR / "crash.log", "a", encoding="utf-8"), all_threads=True)
    except Exception:
        pass


def is_single_instance() -> bool:
    if os.name != "nt":
        return True
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW.restype = ctypes.c_void_p
    h = k32.CreateMutexW(None, False, MUTEX)
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


# ---------- 开机自启 ----------
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def autostart_set(enable: bool) -> None:
    import winreg

    exe = str(Path(sys.executable))
    args = " --silent"
    if getattr(sys, "frozen", False):
        cmd = f'"{exe}"{args}'
    else:
        cmd = f'"{exe}" -m sounddeck{args}'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if enable:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except FileNotFoundError:
                pass


def autostart_status() -> bool:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
            return True
    except OSError:
        return False


# ---------- 托盘 ----------
class Tray:
    def __init__(self, app, on_show, on_quit) -> None:
        self.app = app
        self.on_show = on_show
        self.on_quit = on_quit
        self.icon = None

    def _icon(self):
        from PIL import Image, ImageDraw

        ico = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "assets" / "icon.ico"
        if ico.exists():
            return Image.open(ico)
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((4, 4, 60, 60), radius=14, fill=(79, 140, 255, 255))
        d.polygon([(24, 18), (48, 32), (24, 46)], fill="white")
        return img

    def run(self) -> None:
        import pystray

        def _play(sid):
            s = self.app.lib.sound(sid)
            if s:
                self.app.engine.play_sound(s, None, "hotkey")

        def recent_items():
            rec = self.app.lib.recent(8)
            return tuple(pystray.MenuItem(s["title"][:30], (lambda *_, sid=s["id"]: _play(sid))) for s in rec) or (pystray.MenuItem("（暂无）", None),)

        items = [
            pystray.MenuItem("打开 SoundDeck", lambda *_: self.on_show(), default=True),
            pystray.MenuItem("播放 / 暂停", lambda *_: self.app.handle_action("play_pause")),
            pystray.MenuItem("停止全部", lambda *_: self.app.engine.stop_all()),
            pystray.MenuItem("随机播放", lambda *_: self.app.engine.play_random(self.app.lib.data.get("selected_category") or None)),
            pystray.MenuItem(lambda item: "静音麦克风" if not self.app.engine.mic_muted else "取消静音麦克风", lambda *_: self.app.handle_action("mic_mute")),
            # 子菜单：第二个参数必须是 Menu（可传可调用以实现动态刷新）；之前误用 menu= 关键字导致托盘线程崩溃、图标消失
            pystray.MenuItem(lambda item: "最近播放", pystray.Menu(recent_items)),
        ]
        for label, fn in getattr(self, "extra_items", []) or []:
            items.append(pystray.MenuItem(label, lambda *_, fn=fn: fn()))
        items += [
            pystray.MenuItem("手机遥控地址", lambda *_: self._copy_url()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda *_: self.on_quit()),
        ]
        menu = pystray.Menu(*items)
        self.icon = pystray.Icon("sounddeck", self._icon(), APP_NAME, menu)
        self.icon.run()

    def _copy_url(self) -> None:
        try:
            from .server import get_lan_addresses

            addrs = get_lan_addresses()
            url = f"http://{addrs[0][1]}:{self.app.port}/remote?token={self.app.token}" if addrs else "未检测到局域网地址"
            import tkinter

            r = tkinter.Tk()
            r.withdraw()
            r.clipboard_clear()
            r.clipboard_append(url)
            r.update()
            r.destroy()
            self._notify(f"遥控地址已复制：{url}")
        except Exception:
            pass

    def _notify(self, msg: str) -> None:
        if self.icon:
            try:
                self.icon.notify(msg, APP_NAME)
            except Exception:
                pass

    def stop(self) -> None:
        """退出时显式移除托盘图标并停止消息循环，避免系统托盘残留僵尸图标。"""
        try:
            if self.icon is not None:
                try:
                    self.icon.visible = False
                except Exception:
                    pass
                self.icon.stop()
        except Exception:
            pass


class _DialogWorker:
    """常驻 STA 线程 + WinForms 消息循环：原生文件对话框即时弹出。

    pywebview 默认把每次 create_file_dialog 放到一个全新的 MTA 线程里跑，
    每次都要冷启动 CLR / COM / shell 对话框，导致弹窗明显延迟。
    这里在启动时预热一次，之后所有对话框复用同一 STA 线程，点开即现。
    """

    _inst = None
    _lock = threading.Lock()

    @classmethod
    def instance(cls):
        with cls._lock:
            if cls._inst is None:
                cls._inst = cls()
            return cls._inst

    def __init__(self) -> None:
        self._ready = threading.Event()
        self._err: Exception | None = None
        self._form = None
        self._Action = None
        threading.Thread(target=self._run, daemon=True, name="sd-dialogs").start()

    def _run(self) -> None:
        try:
            ctypes.windll.ole32.OleInitialize(None)  # STA：shell 文件对话框要求
            import clr

            clr.AddReference("System.Windows.Forms")
            from System import Action
            from System.Windows.Forms import Application, Form

            self._Action = Action
            self._form = Form()
            _ = self._form.Handle  # 强制创建句柄，BeginInvoke 才可用
            self._ready.set()
            Application.Run()
        except Exception as exc:  # 预热失败则回退到 pywebview 直连
            self._err = exc
            self._ready.set()

    def call(self, fn, timeout: float = 600):
        if not self._ready.wait(8):
            raise RuntimeError("对话框线程未就绪")
        if self._err is not None:
            raise self._err
        box: dict = {}
        done = threading.Event()

        def wrap():
            try:
                box["r"] = fn()
            except Exception as exc:
                box["e"] = exc
            finally:
                done.set()

        self._form.BeginInvoke(self._Action(wrap))
        if not done.wait(timeout):
            raise TimeoutError("对话框超时")
        if "e" in box:
            raise box["e"]
        return box.get("r")


class NativeApi:
    """暴露给前端 window.pywebview.api 的原生能力：系统文件夹/文件/保存对话框、打开外链。"""

    def __init__(self) -> None:
        self.window = None
        self._last_error: Exception | None = None  # 最近一次原生对话框异常，供调用方决定是否走备用方案

    def _dlg(self, kind, *a, **kw):
        import webview

        self._last_error = None
        for _ in range(50):
            if self.window is not None:
                break
            time.sleep(0.05)
        if self.window is None:
            self._last_error = RuntimeError("主窗口尚未就绪，无法打开对话框")
            logs.error(self._last_error)
            return None
        try:
            t0 = time.time()
            directory = kw.get("directory", "") or ""
            allow_multiple = kw.get("allow_multiple", False)
            save_filename = kw.get("save_filename", "")
            file_types = kw.get("file_types", ())
            from webview.util import parse_file_type

            for f in file_types:
                parse_file_type(f)
            if not os.path.exists(directory):
                directory = ""
            uid = self.window.uid
            gui = self.window.gui

            def job():
                return gui.create_file_dialog(kind, directory, allow_multiple, save_filename, file_types, uid)

            try:
                r = _DialogWorker.instance().call(job)
            except Exception as wexc:
                logs.error("对话框线程不可用，回退直连", wexc)
                r = self.window.create_file_dialog(kind, *a, **kw)
            logs.info("文件选择器 kind=%s 返回=%s (%.1fs)", kind, r, time.time() - t0)
            return r
        except Exception as exc:
            self._last_error = exc
            logs.error(f"文件选择器 kind={kind} 失败", exc)
            return None

    @staticmethod
    def _ps_dialog(ps_script: str) -> list[str]:
        """pywebview 原生对话框异常时的备用方案：用 PowerShell 调 WinForms 对话框（无需额外依赖）。"""
        try:
            cmd = ["powershell", "-NoProfile", "-STA", "-Command", ps_script]
            out = subprocess.run(cmd, capture_output=True, text=True, timeout=600, encoding="utf-8", creationflags=0x08000000).stdout
            lines = [x.strip() for x in out.splitlines() if x.strip()]
            logs.info("PowerShell 备用对话框返回 %d 项: %s", len(lines), lines[:5])
            return lines
        except Exception as exc:
            logs.error("PowerShell 备用对话框失败", exc)
            return []

    def pick_folder(self):
        import webview

        r = self._dlg(webview.FOLDER_DIALOG)
        if r is None and self._last_error is not None:
            r = self._ps_dialog(
                "Add-Type -AssemblyName System.Windows.Forms; $f = New-Object System.Windows.Forms.FolderBrowserDialog; "
                "if ($f.ShowDialog() -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; Write-Output $f.SelectedPath }"
            )
        if not r:
            return None
        p = r[0] if isinstance(r, (list, tuple)) else str(r)
        # 资源管理器「复制为路径」会带引号；部分后端返回的元组首项可能为空
        p = str(p).strip().strip('"').strip("'")
        logs.info("选择文件夹: %s", p)
        return p or None

    def pick_files(self):
        import webview

        # file_types 必须是「描述 (*.a;*.b)」格式，之前写成「描述 (*.a)|*.*」会导致对话框异常、按钮无反应
        r = self._dlg(webview.OPEN_DIALOG, allow_multiple=True, file_types=("音视频 (*.mp3;*.wav;*.flac;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.mp4;*.m4v;*.mkv;*.webm;*.mov;*.avi;*.wmv)", "声音包 (*.sdpack)", "所有文件 (*.*)"))
        if r is None and self._last_error is not None:
            r = self._ps_dialog(
                "Add-Type -AssemblyName System.Windows.Forms; $d = New-Object System.Windows.Forms.OpenFileDialog; $d.Multiselect = $true; "
                "$d.Filter = '音视频|*.mp3;*.wav;*.flac;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.mp4;*.m4v;*.mkv;*.webm;*.mov;*.avi;*.wmv|声音包|*.sdpack|所有文件|*.*'; "
                "if ($d.ShowDialog() -eq 'OK') { [Console]::OutputEncoding = [Text.Encoding]::UTF8; $d.FileNames | ForEach-Object { Write-Output $_ } }"
            )
        if not r:
            return None
        out = []
        for x in (r if isinstance(r, (list, tuple)) else [r]):
            s = str(x).strip().strip('"')
            if s:
                out.append(s)
        logs.info("选择文件 %d 个: %s", len(out), out[:5])
        return out or None

    def last_error(self) -> str:
        """前端在 pick_* 返回空后调用：非空表示对话框出错（而非用户取消），用于给出提示。"""
        return str(self._last_error) if self._last_error else ""

    def pick_save(self, name: str = "sound"):
        import webview

        r = self._dlg(webview.SAVE_DIALOG, save_filename=name or "sound")
        if not r:
            return None
        p = r[0] if isinstance(r, (list, tuple)) else r  # pywebview 返回 (路径,) 元组，之前 str(r) 会得到 "('C:\\\\x',)"
        return str(p).strip().strip('"') or None

    def open_url(self, url: str) -> None:
        import webbrowser

        webbrowser.open(url)

    def minimize(self) -> None:
        if self.window is not None:
            try:
                self.window.minimize()
            except Exception:
                pass

    def hide_overlay(self) -> None:
        if self.overlay_hide:
            try:
                self.overlay_hide()
            except Exception:
                pass


class Overlay:
    """悬浮窗：独立无边框置顶小窗，WS_EX_NOACTIVATE 保证永不抢焦点（游戏全屏/窗口化下均安全）。
    由引擎事件驱动显示/隐藏，内容通过 evaluate_js 更新（不会激活窗口）。"""

    def __init__(self, app) -> None:
        self.app = app
        self.win = None
        self.visible = False
        self._timer = None
        ui = app.lib.settings.get("ui", {}) or {}
        self._pos = ui.get("overlay_pos") or None
        saved_size = ui.get("overlay_size")
        # 旧默认尺寸（360×236）平滑迁移到新的紧凑默认；用户手动调过的尺寸保持不变
        if saved_size and saved_size != [360, 236]:
            self._size = saved_size
        else:
            self._size = [296, 168]
        self._topmost = bool(ui.get("overlay_topmost", True))

    def create(self) -> None:
        import webview

        url = f"http://127.0.0.1:{self.app.port}/overlay?token={self.app.token}"
        x, y = (self._pos["x"], self._pos["y"]) if isinstance(self._pos, dict) and "x" in self._pos else (None, None)
        try:
            ow, oh = int(self._size[0]), int(self._size[1])
        except Exception:
            ow, oh = 360, 236
        kw = dict(width=ow, height=oh, frameless=True, on_top=True, easy_drag=False, transparent=True, hidden=True, background_color="#000000", text_select=False)  # 高度含热栏格与任务流进度
        if x is not None:
            kw["x"], kw["y"] = x, y
        else:
            import ctypes

            sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
            kw["x"], kw["y"] = sw - 400, 24
        self.win = webview.create_window("SoundDeck Overlay", url, **kw)
        try:
            self.win.events.loaded += self._on_loaded
        except Exception:
            pass
        self.app.engine.on_event(self._on_event)

    def _on_loaded(self) -> None:
        try:
            self._no_activate()
            self.win.dom.get_element("body").on("drop", self._on_drop)
        except Exception:
            pass
        try:
            self.apply_topmost()
        except Exception:
            pass
        if self.mode() == "always":
            self.show()
        else:
            try:
                self.win.hide()
            except Exception:
                pass

    def _on_drop(self, event) -> None:
        """把文件拖到悬浮窗即加入库（全局拖放的落地替代方案）。"""
        import json

        try:
            files = [f.get("pywebviewFullPath") for f in (event.get("dataTransfer") or {}).get("files", [])]
            files = [f for f in files if f]
            if files:
                threading.Thread(target=self._import, args=(files,), daemon=True).start()
        except Exception:
            pass

    def _import(self, files: list[str]) -> None:
        try:
            import urllib.request

            req = urllib.request.Request(f"http://127.0.0.1:{self.app.port}/api/sounds", data=json.dumps({"paths": files}).encode("utf-8"), headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=10).read()
        except Exception:
            pass

    def _no_activate(self) -> None:
        """WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW：不激活、不进任务栏/Alt+Tab。"""
        if os.name != "nt":
            return
        try:
            import ctypes

            hwnd = int(self.win.native.Handle)
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x80
            st = ctypes.windll.user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, st | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def show(self) -> None:
        if self.win is None or self.visible:
            return
        try:
            self.win.show()
            self.visible = True
            if self._timer:
                self._timer.cancel()
        except Exception:
            pass

    def hide(self) -> None:
        if self.win is None or not self.visible:
            return
        try:
            self._save_pos()
            self.win.hide()
        except Exception:
            pass
        self.visible = False

    def _save_pos(self) -> None:
        ui = self.app.lib.settings.setdefault("ui", {})
        try:
            x, y = self.win.x, self.win.y
            ui["overlay_pos"] = {"x": x, "y": y}
        except Exception:
            pass
        try:
            w, h = self.win.width, self.win.height
            if w and h:
                ui["overlay_size"] = [int(w), int(h)]
        except Exception:
            pass

    def set_topmost(self, on: bool) -> None:
        """切换悬浮窗是否始终置顶（HWND_TOPMOST / NOTOPMOST），并持久化到设置。"""
        self._topmost = bool(on)
        ui = self.app.lib.settings.setdefault("ui", {})
        ui["overlay_topmost"] = self._topmost
        if self.win is None:
            return
        try:
            import ctypes

            hwnd = int(self.win.native.Handle)
            HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
            SWP_NOMOVE, SWP_NOSIZE, SWP_NOACTIVATE = 0x0002, 0x0001, 0x0010
            ctypes.windll.user32.SetWindowPos(
                hwnd,
                HWND_TOPMOST if self._topmost else HWND_NOTOPMOST,
                0, 0, 0, 0,
                SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
            )
        except Exception:
            pass

    def apply_topmost(self) -> None:
        """启动/重载后按持久化状态应用一次置顶。"""
        self.set_topmost(self._topmost)

    def toggle(self) -> None:
        self.hide() if self.visible else self.show()

    def _on_event(self, event: str, data: dict) -> None:
        mode = self.mode()
        if event == "sound_started":
            if mode != "off":
                self.show()
        elif event == "sound_ended":
            if self.visible and mode == "playing":
                self._timer = threading.Timer(1.5, self.hide)
                self._timer.daemon = True
                self._timer.start()

    def mode(self) -> str:
        return self.app.lib.settings.get("ui", {}).get("overlay_mode", "playing")

    def resize(self, width: Optional[int] = None, height: Optional[int] = None) -> None:
        """按前端量到的卡片实际尺寸自适应窗口，避免固定窗口高度在卡片下方露出黑边。"""
        if self.win is None:
            return
        try:
            w = int(width) if width else self.win.width
            h = int(height) if height else self.win.height
            if w > 120 and h > 60:
                self.win.resize(w, h)
        except Exception:
            pass

    def apply_mode(self) -> None:
        """设置变更后同步：always → 常驻；playing → 空闲时隐藏；off → 隐藏。"""
        m = self.mode()
        if m == "always":
            self.show()
        elif m == "playing" and self.visible and self.app.engine.status == "stopped":
            self.hide()
        elif m == "off":
            self.hide()


def _attach_console() -> None:
    """无控制台的 exe 被脚本调用 --rc 时，附加到父进程控制台以便打印结果。"""
    if os.name != "nt" or sys.stdout is not None:
        return
    try:
        import ctypes

        if ctypes.windll.kernel32.AttachConsole(-1):
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="SoundDeck")
    parser.add_argument("--console", action="store_true", help="显示控制台输出")
    parser.add_argument("--no-tray", action="store_true")
    parser.add_argument("--no-window", action="store_true")
    parser.add_argument("--silent", action="store_true", help="静默启动（不开窗口）")
    parser.add_argument("--autostart", choices=["on", "off", "status"])
    parser.add_argument("--rc", help="执行 Remote Control 命令，例如 DoPlaySound(1)")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--selftest-dialog", action="store_true", help="自检常驻对话框线程后退出")
    args = parser.parse_args(argv)

    if args.selftest_dialog:
        data_dir()
        w = _DialogWorker.instance()
        t0 = time.time()
        r = w.call(lambda: 42, timeout=20)
        warm = time.time() - t0
        t0 = time.time()
        r2 = w.call(lambda: "ok", timeout=5)
        print(f"dialog-worker warmup={warm:.2f}s second={time.time() - t0:.3f}s result={r}/{r2} err={w._err}")
        return 0 if (r == 42 and r2 == "ok" and w._err is None) else 1

    if args.autostart:
        if args.autostart == "status":
            print("on" if autostart_status() else "off")
        else:
            autostart_set(args.autostart == "on")
            print(f"autostart {args.autostart}")
        return 0

    if args.rc:
        _attach_console()
        from .rc_client import send as rc_send

        resp = rc_send(args.rc, pipe="sounddeck_remote_control")
        print(resp or "SoundDeck 未运行")
        return 0 if resp else 1

    if not is_single_instance():
        shown = False
        for _ in range(10):  # 旧实例可能正在启动，最多等 2 秒
            try:
                from .rc_client import send as rc_send

                rc_send("ShowWindow()", pipe="sounddeck_remote_control")
                shown = True
                break
            except Exception:
                time.sleep(0.2)
        if not shown:
            # 有实例占着互斥量但唤不起窗口（例如无窗口模式的后台实例）：明确告知，而不是静默退出
            ctypes.windll.user32.MessageBoxW(None, "SoundDeck 已在运行（可能在托盘或后台），请先退出后再打开。", "SoundDeck", 0x40)
        return 0

    data_dir()
    install_crash_log()

    from .server import App

    app = App(data_dir())
    if args.port:
        app.port = args.port
    app.start()
    from .power import KeepAwake

    awake = KeepAwake()
    awake.start()
    from . import logs

    logs.startup_banner(getattr(sys.modules["sounddeck.server"], "__version__", "?"), app.port)
    if not args.no_tray:
        if autostart_status():
            app.lib.settings["autostart"] = True

    quit_event = threading.Event()
    window = None

    def on_quit() -> None:
        quit_event.set()
        if tray is not None:
            tray.stop()
        if window is not None:
            try:
                window.destroy()
            except Exception:
                pass

    def on_show() -> None:
        if window is None:
            return
        try:
            window.show()
            window.restore() if hasattr(window, "restore") else None
        except Exception:
            pass

    app.show_window = on_show
    overlay = None
    if not args.no_window:
        overlay = Overlay(app)
        app.overlay = overlay

    tray = None
    if not args.no_tray:
        tray = Tray(app, on_show, on_quit)
        if overlay:
            tray.extra_items = [("悬浮窗 开/关", lambda *_: overlay.toggle())]
        threading.Thread(target=tray.run, daemon=True, name="sd-tray").start()

    if not args.no_window:
        import webview

        url = f"http://127.0.0.1:{app.port}/?token={app.token}"
        # 按屏幕尺寸自适应并居中
        sw_, sh_ = (ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)) if os.name == "nt" else (1280, 820)
        w_, h_ = (min(1280, sw_ - 80), min(820, sh_ - 120))
        window = webview.create_window(
            APP_NAME, url, width=w_, height=h_, min_size=(980, 640), background_color="#0f1117",
            text_select=True, confirm_close=False, js_api=NativeApi(),
        )
        overlay.create()

        def on_drop(event):
            import json

            try:
                files = [f.get("pywebviewFullPath") for f in (event.get("dataTransfer") or {}).get("files", [])]
                files = [f for f in files if f]
                if files:
                    window.evaluate_js(f"window.__onDrop && window.__onDrop({json.dumps(files)})")
            except Exception:
                pass

        def on_loaded():
            try:
                window.dom.get_element("body").on("drop", on_drop)
            except Exception:
                pass

        def on_closing():
            if not quit_event.is_set() and app.lib.settings.get("silent_start", True):
                window.hide()
                return False  # 取消关闭，最小化到托盘
            return True

        def on_closed():
            quit_event.set()

        native = None
        try:
            native = window.js_api
            native.window = window
            if overlay:
                native.overlay_hide = overlay.hide
        except Exception:
            pass
        # 预热常驻对话框线程：首次点开「浏览/另存为」即现，不再冷启动
        threading.Thread(target=lambda: _DialogWorker.instance(), daemon=True, name="sd-dialog-prewarm").start()
        try:
            window.events.closing += on_closing
            window.events.closed += on_closed
            window.events.loaded += on_loaded
        except Exception:
            pass
        webview.start(gui="edgechromium", private_mode=False, storage_path=str(APP_DIR / "webview"), debug=False)
    else:
        # 无窗口模式：托盘常驻
        while not quit_event.is_set():
            quit_event.wait(0.5)

    try:
        awake.stop()
    except Exception:
        pass
    try:
        if tray is not None:
            tray.stop()
    except Exception:
        pass
    try:
        app.engine.shutdown()
        if app.hotkeys:
            app.hotkeys.shutdown()
        app.lib.save()
    except Exception:
        pass
    # 先移除全局键盘/鼠标钩子，再直接退出：避免解释器收尾阶段钩子线程触发访问冲突
    try:
        import keyboard
        import mouse

        keyboard.unhook_all()
        mouse.unhook_all()
    except Exception:
        pass
    os._exit(0)


if __name__ == "__main__":
    sys.exit(main())
