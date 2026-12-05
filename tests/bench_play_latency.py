"""量化 v1.3.3 播放路径优化：对比 prescan 开/关的解码器创建耗时，以及响度分析耗时。"""
import sys, time, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
from sounddeck import media
from sounddeck.bass import get_bass

tmp = Path(tempfile.mkdtemp(prefix="sd-bench-"))
sr = 44100
secs = 180  # 3 分钟音乐，模拟真实曲目
t = np.linspace(0, secs, sr * secs, endpoint=False)
arr = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
stereo = np.repeat(arr[:, None], 2, axis=1).reshape(-1)
wav = tmp / "song.wav"
media.save_wav(str(wav), stereo, sr, 2)
mp3 = tmp / "song.mp3"
media.encode_pcm(str(wav), "mp3", str(mp3))

b = get_bass()
for label, path in [("WAV", str(wav)), ("MP3", str(mp3))]:
    # 冷启动各测 3 次取均值
    def timeit(fn, n=3):
        xs = []
        for _ in range(n):
            t0 = time.perf_counter()
            h = fn()
            xs.append(time.perf_counter() - t0)
            if h:
                b.free(h)
        return sum(xs) / len(xs)
    pre = timeit(lambda: b.create_decoder(path, prescan=True))
    nop = timeit(lambda: b.create_decoder(path, prescan=False))
    print(f"{label}: create_decoder prescan=True {pre*1000:.1f}ms | prescan=False {nop*1000:.1f}ms | 提速 {pre/max(nop,1e-6):.1f}x")

# 响度整文件分析（旧版首次播放会在锁内同步做类似解码）
t0 = time.perf_counter()
pcm, s, c = b.decode_all(str(mp3))
from sounddeck.loudness import measure_lufs
lufs = measure_lufs(pcm, s, c)
print(f"MP3 整文件解码+响度分析（旧版阻塞播放路径）：{(time.perf_counter()-t0)*1000:.1f}ms → v1.3.3 移到后台")
print("BENCH_DONE")