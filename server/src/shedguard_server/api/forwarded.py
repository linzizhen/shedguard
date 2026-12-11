"""可信代理：在反向代理后面时，按真实客户端 IP 限流。

问题：`request.client.host` 在 Caddy / Nginx 后面永远是代理自己的地址（127.0.0.1），
于是所有用户共用一个令牌桶，限流形同虚设。

为什么不能无条件采信 `X-Forwarded-For`：它是客户端可以随便伪造的头。
如果谁都能改它，攻击者只要每次换个假 IP，就能完全绕过限流。

正确做法（与主流框架一致）：
1. 只有当**直连对端**（`request.client.host`）在可信代理白名单里时，才看转发头；
2. `X-Forwarded-For` 是 `客户端, 代理1, 代理2` 这样的链，从右往左跳过可信代理，
   第一个不可信的地址才是真实客户端；
3. 白名单为空（默认）时完全忽略转发头，行为与之前一致。
"""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable

from starlette.requests import Request

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def parse_trusted_proxies(raw: Iterable[str]) -> tuple[Network, ...]:
    """把配置里的地址解析成网段；非法值直接报错（由配置层在启动时拒绝）。

    `127.0.0.1` 会按 /32 处理，`10.0.0.0/8` 原样接受，IPv6 同理。
    """
    networks: list[Network] = []
    for item in raw:
        text = item.strip()
        if not text:
            continue
        networks.append(ipaddress.ip_network(text, strict=False))
    return tuple(networks)


def _is_trusted(address: str, trusted: tuple[Network, ...]) -> bool:
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return False
    return any(parsed in network for network in trusted)


def client_host(
    request: Request,
    trusted: tuple[Network, ...] = (),
) -> str:
    """真实客户端 IP。

    - 没有可信代理配置：直接返回直连地址（不读任何转发头）；
    - 直连对端不可信：同样返回直连地址（可能是别人伪造链的中间人）；
    - 直连对端可信：从 `X-Forwarded-For` 右往左找第一个不可信的地址。
    """
    peer = request.client.host if request.client is not None else "unknown"
    if not trusted or not _is_trusted(peer, trusted):
        return peer

    forwarded = request.headers.get("x-forwarded-for", "")
    if not forwarded:
        return peer

    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    for address in reversed(chain):
        if not _is_trusted(address, trusted):
            return address
    # 整条链都是可信代理：最左边那个就是最初的来源。
    return chain[0] if chain else peer
