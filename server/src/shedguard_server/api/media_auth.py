"""媒体读取的身份解析：请求头 → 短时媒体令牌 → 旧的查询参数令牌。

三者优先级是刻意的：

1. `Authorization: Bearer`：最安全，适合能带请求头的客户端（原生 App、脚本）。
2. `?media_token=`：短时签名令牌，5 分钟过期，给 `<img>` / `<Image>` 这类加不了头的场景。
3. `?token=`：长期令牌，**仅为兼容旧版 App 保留**，新代码不要再用；它会把令牌写进
   访问日志与 Referer，是 P38③ 要清掉的那条路。
"""

from __future__ import annotations

from fastapi import Request

from shedguard_server.config import Settings
from shedguard_server.domain.user import User
from shedguard_server.errors import UnauthorizedError
from shedguard_server.infra.auth import hash_token
from shedguard_server.infra.repository import UserRepository
from shedguard_server.infra.signing import MediaTokenSigner


def resolve_media_viewer(
    request: Request,
    *,
    settings: Settings,
    users: UserRepository,
    signer: MediaTokenSigner,
) -> User | None:
    """返回当前查看者；鉴权关闭时返回 None（调用方按「不限制」处理）。"""
    if not settings.auth_enabled:
        return None

    scheme, _, credential = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() == "bearer" and credential.strip():
        user = users.find_by_token_hash(hash_token(credential.strip()))
        if user is not None:
            return user

    media_token = request.query_params.get("media_token", "")
    if media_token:
        user_id = signer.verify(media_token)
        if user_id:
            user = users.get(user_id)
            if user is not None:
                return user

    legacy = request.query_params.get("token", "")
    if legacy:
        user = users.find_by_token_hash(hash_token(legacy))
        if user is not None:
            return user

    raise UnauthorizedError("需要访问令牌")
