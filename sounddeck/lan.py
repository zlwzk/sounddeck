"""网络地址发现（零第三方依赖）：枚举本机局域网 / 热点 / USB 共享 / 公网 IPv4 / IPv6 全局地址。

移植自 CompanionDeck：所有地址来自本机网卡与系统网络能力，不依赖组网软件、隧道或第三方账号。
"""

from __future__ import annotations

import ipaddress
import re
import socket
import urllib.request
from typing import Optional

_HOTSPOT_NET = ipaddress.IPv4Network("192.168.137.0/24")  # Windows 移动热点默认网段
_USB_NETS = [
    ipaddress.IPv4Network("192.168.42.0/24"),  # Android USB 网络共享（RNDIS）默认网段
    ipaddress.IPv4Network("172.20.10.0/28"),   # iOS 个人热点 / USB（NCM）默认网段
]
_TEREDO_NET = ipaddress.IPv6Network("2001:0000::/32")  # Teredo 隧道，非公网可直连
_SIXTOFOUR_NET = ipaddress.IPv6Network("2002::/16")  # 6to4 隧道，非公网可直连
_PUBLIC_IP_PROBES = [
    "https://ip.sb",
    "https://api.ipify.org",
    "https://myip.ipip.net",
]


def classify(ip: str) -> str:
    """返回地址类型：loopback / usb / lan / hotspot / public / linklocal / ula / global6 / other。"""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return "other"
    if addr.is_loopback:
        return "loopback"
    if addr.version == 4:
        if addr in _HOTSPOT_NET:
            return "hotspot"
        if any(addr in n for n in _USB_NETS):
            return "usb"
        if addr in ipaddress.IPv4Network("169.254.0.0/16"):
            return "linklocal"  # APIPA
        if addr.is_private:  # 10.x / 172.16-31.x / 192.168.x
            return "lan"
        return "public"
    # IPv6
    if addr.is_link_local:  # fe80::/10
        return "linklocal"
    if addr in _TEREDO_NET or addr in _SIXTOFOUR_NET:
        return "other"  # Teredo / 6to4 隧道地址无法用于公网直连
    if addr.is_private:  # fc00::/7 ULA
        return "ula"
    return "global6"


def _enum_addrs() -> list[str]:
    addrs: list[str] = []

    # UDP 出口探测（不真正发包），拿到最可能被路由的主 IPv4
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip:
            addrs.append(ip)
    except OSError:
        pass

    # 按主机名枚举所有网卡 IPv4 + IPv6
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, family):
                ip = info[4][0]
                if "%" in ip:  # 去掉 IPv6 scope id
                    ip = ip.split("%", 1)[0]
                if ip not in addrs:
                    addrs.append(ip)
        except OSError:
            pass

    return addrs


def _by_kind(kind: str) -> list[str]:
    return [ip for ip in _enum_addrs() if classify(ip) == kind]


def lan_ips() -> list[str]:
    return _by_kind("lan")


def hotspot_ips() -> list[str]:
    return _by_kind("hotspot")


def usb_ips() -> list[str]:
    return _by_kind("usb")


def public_ips() -> list[str]:
    return _by_kind("public")


def global6_ips() -> list[str]:
    return _by_kind("global6")


def detect_public_ipv4() -> Optional[str]:
    """探测出口公网 IPv4（只读探测，不下载任何软件）。需要路由器转发端口才能被外部访问。"""
    for url in _PUBLIC_IP_PROBES:
        try:
            with urllib.request.urlopen(url, timeout=4) as resp:
                text = resp.read().decode("utf-8", "ignore").strip()
            m = re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", text)
            if m:
                return m.group(0)
        except Exception:  # noqa: BLE001
            continue
    return None


_CHANNEL_META = [
    ("hotspot", "电脑热点", "手机连电脑移动热点"),
    ("usb", "USB 共享", "手机开启 USB 网络共享后直连"),
    ("lan", "局域网", "手机连同一 Wi-Fi"),
    ("global6", "IPv6 直连", "需路由器放行 IPv6 入站"),
]


def urls_by_channel(port: int, token: str = "") -> list[dict]:
    """按使用通道聚合访问地址，供连接中心 / 横幅展示。"""
    by_kind = {
        "hotspot": hotspot_ips(),
        "usb": usb_ips(),
        "lan": lan_ips(),
        "global6": global6_ips(),
    }
    suffix = f"?token={token}" if token else ""
    channels: list[dict] = []
    for kind, label, hint in _CHANNEL_META:
        for ip in by_kind[kind]:
            host = f"[{ip}]" if ":" in ip else ip
            channels.append({"channel": label, "kind": kind, "url": f"http://{host}:{port}/remote{suffix}", "hint": hint})
    return channels
