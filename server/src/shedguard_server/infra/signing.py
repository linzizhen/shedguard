"""短时媒体令牌：让 `<img>` / `<Image>` 这类不能带请求头的场景不再把长期令牌写进 URL。

背景：图片读取原来允许 `?token=<匿名令牌>`。令牌一旦进 URL，就会落进访问日志、
Referer、截图和浏览器历史——而它是长期有效的，等于把账号钥匙贴在了门上。

做法：用 `settings.secret_key` 派生 HMAC 密钥，签一个 `user_id.exp.sig` 的短令牌
（默认 5 分钟）。媒体接口接受 `?media_token=`，校验签名与过期时间后按该用户读取。
长期令牌仍可用 `Authorization: Bearer` 传，不再建议放 URL。

安全边界：
- 密钥为空时**不签发**（返回 503），而不是退化成「谁都能读」。
- 签名覆盖 `user_id` 与 `exp`，改任一位都会校验失败。
- 过期即失效；不做吊销列表——5 分钟的窗口里，吊销的收益小于复杂度。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import time

#: 派生密钥用的盐；改它会让所有已签发的令牌立刻失效。
_KEY_SALT = b"shedguard.media.token.v1"

#: 默认有效期（秒）。够页面加载完，又不至于被长期复用。
DEFAULT_TTL_SECONDS = 300


class MediaTokenSigner:
    def __init__(self, secret: str) -> None:
        self._secret = secret
        self._key = (
            hmac.new(secret.encode("utf-8"), _KEY_SALT, hashlib.sha256).digest() if secret else b""
        )

    @property
    def available(self) -> bool:
        """没有配置 `secret_key` 时不签发令牌，由调用方回 503。"""
        return bool(self._key)

    def issue(self, user_id: str, *, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> tuple[str, int]:
        if not self._key:
            msg = "未配置 secret_key，无法签发媒体令牌"
            raise RuntimeError(msg)
        expires_at = int(time.time()) + max(1, ttl_seconds)
        return self._encode(user_id, expires_at), expires_at

    def verify(self, token: str) -> str | None:
        """校验通过返回 user_id，否则 None（含过期、篡改、格式错误）。"""
        if not self._key or not token:
            return None
        parts = token.split(".")
        if len(parts) != 3:
            return None
        user_id, expires_raw, signature = parts
        try:
            expires_at = int(expires_raw)
        except ValueError:
            return None
        if expires_at < int(time.time()):
            return None
        if not hmac.compare_digest(signature, self._sign(user_id, expires_at)):
            return None
        return user_id

    def _encode(self, user_id: str, expires_at: int) -> str:
        return f"{user_id}.{expires_at}.{self._sign(user_id, expires_at)}"

    def _sign(self, user_id: str, expires_at: int) -> str:
        message = f"{user_id}.{expires_at}".encode()
        digest = hmac.new(self._key, message, hashlib.sha256).digest()
        # URL 安全：去掉 padding，避免在查询串里再编码一次。
        return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")
