"""P3 遥控对等 + USB 直连 + 连接中心回归：

1. 多通道地址分类（局域网 / 热点 / USB / 公网 / 链路本地 / ULA）；
2. 按通道聚合遥控 URL；
3. USB adb 探测在无 adb / 无设备时优雅降级；
4. GitHub Release 资产直链解析（安装包 / 绿色单文件）。
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(r"E:\DoubaoProjects\sounddeck")
sys.path.insert(0, str(ROOT))

from sounddeck import lan, usb  # noqa: E402
from sounddeck.server import parse_release_assets  # noqa: E402

fails = []


def check(name: str, cond: bool, extra: str = "") -> None:
    print(("PASS " if cond else "FAIL ") + name, extra if not cond else "")
    if not cond:
        fails.append(name)


# ---------- 1. 地址分类 ----------
cases = {
    "127.0.0.1": "loopback",
    "192.168.1.5": "lan",
    "10.0.0.2": "lan",
    "172.20.30.4": "lan",
    "192.168.137.20": "hotspot",
    "192.168.42.13": "usb",
    "172.20.10.6": "usb",
    "8.8.8.8": "public",
    "169.254.1.2": "linklocal",
}
for ip, want in cases.items():
    check(f"分类 {ip} -> {want}", lan.classify(ip) == want)

# IPv6：链路本地 / ULA / 全局
check("IPv6 链路本地", lan.classify("fe80::1") == "linklocal")
check("IPv6 ULA", lan.classify("fd00::1") == "ula")

# ---------- 2. 聚合 URL ----------
urls = lan.urls_by_channel(17931, "tok123")
check("聚合结果为列表", isinstance(urls, list))
for entry in urls:
    check(f"条目字段完整 {entry.get('url')}", {"channel", "kind", "url", "hint"} <= set(entry))
    check("URL 带端口与 token", f":17931/remote?token=tok123" in entry["url"])

# ---------- 3. USB 优雅降级 ----------
status = usb.devices_status()
check("设备状态返回列表", isinstance(status, list))
check("无设备时为空列表", status == [] or all(len(x) == 2 for x in status))
check("adb 路径为字符串或 None", usb.adb_path() is None or isinstance(usb.adb_path(), str))
ok, msg = usb.reverse_with_retry(17931, attempts=1)
check("无设备桥接返回 ok=False", ok is False)
check("桥接失败有提示", isinstance(msg, str) and msg)

# ---------- 4. Release 资产解析 ----------
assets = [
    {"name": "SoundDeck-Setup-1.3.4.exe", "browser_download_url": "https://x/Setup.exe"},
    {"name": "SoundDeck.exe", "browser_download_url": "https://x/portable.exe"},
    {"name": "source.zip", "browser_download_url": "https://x/src.zip"},
]
parsed = parse_release_assets(assets)
check("识别安装包直链", parsed["installer_url"] == "https://x/Setup.exe")
check("识别绿色单文件直链", parsed["portable_url"] == "https://x/portable.exe")
check("无资产时返回空链", parse_release_assets([]) == {"installer_url": "", "portable_url": ""})

print("\nRESULT ok=%d fail=%d" % (len(fails) == 0 and 1 or 0, len(fails)))
sys.exit(1 if fails else 0)
