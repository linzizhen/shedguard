"""可信代理与真实客户端 IP 的单元测试。

核心要证明的是：**不信任的来源伪造 `X-Forwarded-For` 不能改变限流的 key**，
而来自可信代理的转发链能正确还原真实客户端。
"""

from __future__ import annotations

import pytest
from starlette.requests import Request

from shedguard_server.api.forwarded import client_host, parse_trusted_proxies
from shedguard_server.api.ratelimit import client_key


def _request(peer: str, forwarded: str | None = None, auth: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode()))
    if auth is not None:
        headers.append((b"authorization", auth.encode()))
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/v1/pets",
        "headers": headers,
        "client": (peer, 5123),
        "server": ("127.0.0.1", 8000),
        "scheme": "http",
        "query_string": b"",
    }
    return Request(scope)


class TestParseTrustedProxies:
    def test_address_becomes_single_host_network(self) -> None:
        networks = parse_trusted_proxies(["127.0.0.1"])
        assert str(networks[0]) == "127.0.0.1/32"

    def test_cidr_and_ipv6(self) -> None:
        networks = parse_trusted_proxies(["10.0.0.0/8", "::1"])
        assert len(networks) == 2

    def test_blank_entries_ignored(self) -> None:
        assert parse_trusted_proxies(["", "  "]) == ()

    def test_invalid_raises(self) -> None:
        with pytest.raises(ValueError):
            parse_trusted_proxies(["300.1.1.1"])


class TestClientHost:
    def test_no_trusted_proxies_ignores_forwarded_header(self) -> None:
        # 这是最关键的一条：没配置可信代理时，伪造的头完全不起作用。
        request = _request("203.0.113.9", forwarded="1.2.3.4")
        assert client_host(request) == "203.0.113.9"

    def test_untrusted_peer_cannot_spoof(self) -> None:
        trusted = parse_trusted_proxies(["127.0.0.1"])
        request = _request("203.0.113.9", forwarded="1.2.3.4")
        assert client_host(request, trusted) == "203.0.113.9"

    def test_trusted_peer_uses_forwarded_client(self) -> None:
        trusted = parse_trusted_proxies(["127.0.0.1"])
        request = _request("127.0.0.1", forwarded="198.51.100.7")
        assert client_host(request, trusted) == "198.51.100.7"

    def test_chain_skips_trusted_hops_from_the_right(self) -> None:
        # 客户端伪造了左边的 6.6.6.6，但真实链路是 198.51.100.7 -> 10.1.1.1(代理) -> 127.0.0.1(代理)
        trusted = parse_trusted_proxies(["127.0.0.1", "10.0.0.0/8"])
        request = _request("127.0.0.1", forwarded="6.6.6.6, 198.51.100.7, 10.1.1.1")
        assert client_host(request, trusted) == "198.51.100.7"

    def test_all_hops_trusted_falls_back_to_leftmost(self) -> None:
        trusted = parse_trusted_proxies(["127.0.0.1", "10.0.0.0/8"])
        request = _request("127.0.0.1", forwarded="10.2.2.2, 10.1.1.1")
        assert client_host(request, trusted) == "10.2.2.2"

    def test_missing_forwarded_header_uses_peer(self) -> None:
        trusted = parse_trusted_proxies(["127.0.0.1"])
        assert client_host(_request("127.0.0.1"), trusted) == "127.0.0.1"


class TestClientKey:
    def test_spoofed_header_does_not_change_key_without_trust(self) -> None:
        real = client_key(_request("203.0.113.9", auth="Bearer abc"))
        spoofed = client_key(
            _request("203.0.113.9", forwarded="1.2.3.4", auth="Bearer abc")
        )
        assert real == spoofed

    def test_trusted_proxy_splits_users_by_real_ip(self) -> None:
        trusted = parse_trusted_proxies(["127.0.0.1"])
        first = client_key(_request("127.0.0.1", forwarded="198.51.100.1"), trusted)
        second = client_key(_request("127.0.0.1", forwarded="198.51.100.2"), trusted)
        # 上反代之后，两个人必须是两个桶，而不是共用 127.0.0.1 那一个。
        assert first != second

    def test_anonymous_key_has_placeholder(self) -> None:
        assert client_key(_request("127.0.0.1")).endswith("#anonymous")