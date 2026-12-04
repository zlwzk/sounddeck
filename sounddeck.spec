# -*- mode: python ; coding: utf-8 -*-
import os
"""SoundDeck PyInstaller 配置：单文件 exe（无控制台），内含 Web UI、BASS 运行库、ffmpeg 与图标。"""

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_dynamic_libs, collect_submodules

block_cipher = None

datas = [
    ("sounddeck/web", "sounddeck/web"),
    ("sounddeck/lib/bass", "sounddeck/lib/bass"),
    ("assets", "assets"),  # 图标等静态资源；语音模型放在工程 models\，不在此目录
]
datas += collect_data_files("qrcode")
datas += collect_data_files("pypinyin")
_datas, _bins, _hidden = collect_all("imageio_ffmpeg")
datas += _datas
binaries = _bins + collect_dynamic_libs("vosk") + collect_dynamic_libs("sounddevice")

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
    "vosk",
    "sounddevice",
    "send2trash",
    "psutil",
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
# 目录版额外携带离线语音模型（约 65MB），用户装完即可用；绿色单文件版首次使用时自动下载
# 语音模型（models\vosk-model-small-cn-0.22）不进 _internal：目录版打包后复制到 exe 旁 models\，单文件版首次开启时自动下载
_model_extra = []
# 模型目录由打包后脚本复制到 dist\SoundDeck\models（exe 旁），voice.py 会优先在这里查找
_model_extra = []
coll = COLLECT(exe_dir, a.binaries, a.zipfiles, a.datas, *_model_extra, strip=False, upx=False, name="SoundDeck")
