"""P3 遥控对等 + USB 直连 + 连接中心回归（pytest 版）：

1. 多通道地址分类（局域网 / 热点 / USB / 公网 / 链路本地 / ULA）；
2. 按通道聚合遥控 URL；
3. USB adb 探测在无 adb / 无设备时优雅降级；
4. GitHub Release 资产直链解析（安装包 / 绿色单文件）。
"""
from __future__ import annotations

import pytest

from sounddeck import lan, usb
from sounddeck.server import parse_release_assets


@pytest.mark.parametrize(
    "ip,want",
    [
        ("127.0.0.1", "loopback"),
        ("192.168.1.5", "lan"),
        ("10.0.0.2", "lan"),
        ("172.20.30.4", "lan"),
        ("192.168.137.20", "hotspot"),
        ("192.168.42.13", "usb"),
        ("172.20.10.6", "usb"),
        ("8.8.8.8", "public"),
        ("169.254.1.2", "linklocal"),
    ],
)
def test_classify_address(ip, want):
    assert lan.classify(ip) == want


def test_classify_ipv6():
    assert lan.classify("fe80::1") == "linklocal"
    assert lan.classify("fd00::1") == "ula"


def test_urls_by_channel():
    urls = lan.urls_by_channel(17931, "tok123")
    assert isinstance(urls, list)
    for entry in urls:
        assert {"channel", "kind", "url", "hint"} <= set(entry)
        assert ":17931/remote?token=tok123" in entry["url"]


def test_usb_graceful_degradation():
    status = usb.devices_status()
    assert isinstance(status, list)
    assert status == [] or all(len(x) == 2 for x in status)
    assert usb.adb_path() is None or isinstance(usb.adb_path(), str)
    ok, msg = usb.reverse_with_retry(17931, attempts=1)
    # 有/无设备环境都应不抛异常：返回布尔成功位与可读提示
    assert isinstance(ok, bool)
    assert isinstance(msg, str) and msg


def test_usb_status_and_ensure_graceful():
    st = usb.status(17931, "tok")
    assert {"available", "adb", "devices", "bridged", "bridge_url"} <= set(st)
    assert ":17931/remote?token=tok" in st["bridge_url"]
    ok, msg, bridged = usb.ensure_reverse(17931)
    # 有/无设备环境都应不抛异常：返回布尔成功位、可读提示与已桥接序列号列表
    assert isinstance(ok, bool)
    assert isinstance(msg, str) and msg
    assert isinstance(bridged, list)


def test_parse_release_assets():
    assets = [
        {"name": "SoundDeck-Setup-1.3.4.exe", "browser_download_url": "https://x/Setup.exe"},
        {"name": "SoundDeck.exe", "browser_download_url": "https://x/portable.exe"},
        {"name": "source.zip", "browser_download_url": "https://x/src.zip"},
    ]
    parsed = parse_release_assets(assets)
    assert parsed["installer_url"] == "https://x/Setup.exe"
    assert parsed["portable_url"] == "https://x/portable.exe"
    assert parse_release_assets([]) == {"installer_url": "", "portable_url": ""}
