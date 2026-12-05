"""QA 服务：进程内启动 App（绕过单实例互斥量），供 smoke_v130 / smoke_routes 连接。"""
import os, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.server import App

data = Path(os.environ.get("APPDATA") or Path.home()) / "SoundDeck"
data.mkdir(parents=True, exist_ok=True)
app = App(data)
app.port = int(sys.argv[1]) if len(sys.argv) > 1 else 17895
app.start()
print(f"QA server on {app.port}", flush=True)
while True:
    time.sleep(1)