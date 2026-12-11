"""短时媒体令牌的单元测试：签发、篡改、过期、无密钥。"""

from __future__ import annotations

import time

from shedguard_server.infra.signing import MediaTokenSigner


class TestMediaTokenSigner:
    def test_issue_then_verify_returns_user(self) -> None:
        signer = MediaTokenSigner("secret-key-for-test")
        token, expires_at = signer.issue("user-1")
        assert expires_at > int(time.time())
        assert signer.verify(token) == "user-1"

    def test_tampered_signature_is_rejected(self) -> None:
        signer = MediaTokenSigner("secret-key-for-test")
        token, _ = signer.issue("user-1")
        user_id, expires_at, signature = token.split(".")
        # 必须保证真的改了一个字符：原来写 `signature[:-1] + "A"`，当末位恰好是 A 时
        # 拼出来的是同一个令牌，测试会随机失败（已实测约 1/3 概率）。
        flipped = ("B" if signature[0] != "B" else "C") + signature[1:]
        assert flipped != signature
        assert signer.verify(f"{user_id}.{expires_at}.{flipped}") is None

    def test_changed_user_id_is_rejected(self) -> None:
        signer = MediaTokenSigner("secret-key-for-test")
        token, expires_at = signer.issue("user-1")
        _, _, signature = token.split(".")
        assert signer.verify(f"user-2.{expires_at}.{signature}") is None

    def test_expired_token_is_rejected(self) -> None:
        signer = MediaTokenSigner("secret-key-for-test")
        past = int(time.time()) - 5
        # 直接构造一个「签发于过去」的令牌；issue() 不允许负数 TTL，所以走内部编码。
        expired = signer._encode("user-1", past)
        assert signer.verify(expired) is None

    def test_different_secret_cannot_verify(self) -> None:
        token, _ = MediaTokenSigner("secret-a").issue("user-1")
        assert MediaTokenSigner("secret-b").verify(token) is None

    def test_empty_secret_is_unavailable(self) -> None:
        signer = MediaTokenSigner("")
        assert signer.available is False
        assert signer.verify("a.b.c") is None
