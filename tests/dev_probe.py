import sys, threading, ctypes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sounddeck.bass import get_bass
b = get_bass()
b.bass.BASS_Init.restype = ctypes.c_int
b.bass.BASS_Init.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
b.bass.BASS_GetDevice.restype = ctypes.c_int
print("main dev before:", b.bass.BASS_GetDevice())
ok = b.bass.BASS_Init(-1, 48000, 0, 0, None)
print("init -1 ok:", ok, "main dev after:", b.bass.BASS_GetDevice())
t = threading.Thread(target=lambda: print("new thread dev:", b.bass.BASS_GetDevice())); t.start(); t.join()
b.bass.BASS_SetDevice(0); print("after SetDevice(0):", b.bass.BASS_GetDevice())
