"""SoundDeck 入口：单实例、崩溃日志、服务、托盘、桌面窗口、开机自启、-rc 命令行。"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
import threading
import time
import traceback
from pathlib import Path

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

        menu = pystray.Menu(
            pystray.MenuItem("打开 SoundDeck", lambda *_: self.on_show(), default=True),
            pystray.MenuItem("播放 / 暂停", lambda *_: self.app.handle_action("play_pause")),
            pystray.MenuItem("停止", lambda *_: self.app.engine.stop()),
            pystray.MenuItem("手机遥控地址", lambda *_: self._copy_url()),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", lambda *_: self.on_quit()),
        )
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


class NativeApi:
    """暴露给前端 window.pywebview.api 的原生能力：系统文件夹/文件/保存对话框、打开外链。"""

    def __init__(self) -> None:
        self.window = None

    def _dlg(self, kind, *a, **kw):
        import webview

        for _ in range(50):
            if self.window is not None:
                break
            time.sleep(0.1)
        if self.window is None:
            return None
        try:
            return self.window.create_file_dialog(kind, *a, **kw)
        except Exception:
            return None

    def pick_folder(self):
        import webview

        r = self._dlg(webview.FOLDER_DIALOG)
        if not r:
            return None
        return r[0] if isinstance(r, (list, tuple)) else str(r)

    def pick_files(self):
        import webview

        r = self._dlg(webview.OPEN_DIALOG, allow_multiple=True, file_types=("音视频 (*.mp3;*.wav;*.flac;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.mp4;*.m4v;*.mkv;*.webm;*.mov;*.avi;*.wmv)|*.*", "所有文件 (*.*)|*.*"))
        return [str(x) for x in r] if r else None

    def pick_save(self, name: str = "sound"):
        import webview

        r = self._dlg(webview.SAVE_DIALOG, save_filename=name or "sound")
        return str(r) if r else None

    def open_url(self, url: str) -> None:
        import webbrowser

        webbrowser.open(url)

    def minimize(self) -> None:
        if self.window is not None:
            try:
                self.window.minimize()
            except Exception:
                pass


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
    args = parser.parse_args(argv)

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
        try:
            from .rc_client import send as rc_send

            rc_send("ShowWindow()", pipe="sounddeck_remote_control")
        except Exception:
            pass
        return 0

    data_dir()
    install_crash_log()

    from .server import App

    app = App(data_dir())
    if args.port:
        app.port = args.port
    app.start()
    if not args.no_tray:
        if autostart_status():
            app.lib.settings["autostart"] = True

    quit_event = threading.Event()
    window = None

    def on_quit() -> None:
        quit_event.set()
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

    tray = None
    if not args.no_tray:
        tray = Tray(app, on_show, on_quit)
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
        except Exception:
            pass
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
        app.engine.shutdown()
        if app.hotkeys:
            app.hotkeys.shutdown()
        app.lib.save()
    except Exception:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
