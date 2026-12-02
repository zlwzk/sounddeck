# -*- mode: python ; coding: utf-8 -*-
"""SoundDeck PyInstaller 配置：单文件 exe（无控制台），内含 Web UI、BASS 运行库、ffmpeg 与图标。"""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

block_cipher = None

datas = [
    ("sounddeck/web", "sounddeck/web"),
    ("sounddeck/lib/bass", "sounddeck/lib/bass"),
    ("assets", "assets"),
]
datas += collect_data_files("qrcode")
datas += collect_data_files("pypinyin")
_datas, _bins, _hidden = collect_all("imageio_ffmpeg")
datas += _datas
binaries = _bins

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops",
    "uvicorn.loops.auto",
    "uvicorn.protocols",
    "uvicorn.protocols.http",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan",
    "uvicorn.lifespan.on",
    "PIL.Image",
    "PIL.ImageDraw",
    "pystray._win32",
    "comtypes",
    "comtypes.client",
    "comtypes.gen",
    "pycaw",
    "pycaw.utils",
    "pycaw.api.endpointvolume",
    "pycaw.api.mmdeviceapi",
    "webview",
    "webview.platforms.edgechromium",
    "webview.platforms.winforms",
    "clr",
    "keyboard",
    "mouse",
    "numpy",
    "mutagen",
    "pypinyin",
    "qrcode",
] + _hidden + collect_submodules("sounddeck")

a = Analysis(
    ["run.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "scipy", "pandas"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="SoundDeck",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/icon.ico",
)

# 目录版（安装包用）：免解压、秒开；单文件版仍作为绿色版分发
exe_dir = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="SoundDeck",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon="assets/icon.ico",
)
coll = COLLECT(exe_dir, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, name="SoundDeck")
