"""第三方目标占位驱动（v1.6.0 不提供真实连接）。

每个类只声明能力、落到基类的 ``require`` 上；真正接入时在此实现 HTTP / WebSocket
握手与指令下发即可，注册名即适配器在配置与界面里引用的标识。
"""

from __future__ import annotations

from typing import Any

from .base import BaseAdapter, register


@register
class ObsAdapter(BaseAdapter):
    """远期 OBS 控制：切换场景、启停录制/直播等（占位，未连接 obs-websocket）。"""

    name = "obs"
    capabilities = {"scene_switch"}

    def action(self, capability: str, payload: dict[str, Any] | None = None) -> Any:
        self.require(capability)
        raise NotImplementedError("OBS 适配器待接入 obs-websocket")


@register
class SpotifyAdapter(BaseAdapter):
    """远期 Spotify 播放控制：播放 / 暂停 / 切歌等（占位，未接入 Web API 与本地客户端）。"""

    name = "spotify"
    capabilities = {"media_control", "play", "stop", "next"}

    def action(self, capability: str, payload: dict[str, Any] | None = None) -> Any:
        self.require(capability)
        raise NotImplementedError("Spotify 适配器待接入官方 API / 本地客户端")
