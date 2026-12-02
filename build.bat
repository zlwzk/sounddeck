@echo off
REM SoundDeck 一键打包：清理 → PyInstaller 单文件 → 输出到 dist\SoundDeck.exe
setlocal
cd /d "%~dp0"
if exist .venv\Scripts\python.exe (set PY=.venv\Scripts\python.exe) else (set PY=python)
set PYTHONIOENCODING=utf-8
"%PY%" -m PyInstaller --clean --noconfirm sounddeck.spec || goto :err
for /f "delims=" %%i in ('dir /b /s dist\SoundDeck.exe') do set EXE=%%i
echo.
echo [OK] %EXE%
exit /b 0
:err
echo [FAIL] 打包失败，请查看上方日志
exit /b 1
