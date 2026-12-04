"""令牌与恢复码的生成与摘要。

服务端从不保存令牌明文；只保存 sha256 十六进制摘要，比对时用摘要。
恢复码同理：注册时返回一次明文，库里只留摘要。
"""

from __future__ import annotations

import hashlib
import secrets

# 32 字节随机数据，token_urlsafe 后约 43 个字符。
TOKEN_BYTES = 32

#: 恢复码字符集：去掉 0/O/1/I 这类易混字符，避免用户抄错。
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
#: 12 位 = 32^12 ≈ 2^60，暴力猜不可能；分三组便于抄写与核对。
RECOVERY_LENGTH = 12


def new_token() -> str:
    """生成一个新的令牌明文，只在注册响应里返回一次。"""
    return secrets.token_urlsafe(TOKEN_BYTES)


def hash_token(raw: str) -> str:
    """令牌摘要；空串或空白串会得到空摘要，避免与有效令牌冲突。"""
    if not raw.strip():
        return ""
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def new_recovery_code() -> str:
    """生成 `XXXX-XXXX-XXXX` 形式的恢复码，只在生成时返回一次。"""
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(RECOVERY_LENGTH))
    return "-".join(raw[index : index + 4] for index in range(0, RECOVERY_LENGTH, 4))


def normalize_recovery_code(raw: str) -> str:
    """去掉分隔符与空白并转大写；用户抄写成小写或用空格分隔也能识别。"""
    return "".join(char for char in raw.upper() if char.isalnum())


def hash_recovery_code(raw: str) -> str:
    """恢复码摘要；空输入返回空串，避免空码匹配到任何账号。"""
    normalized = normalize_recovery_code(raw)
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()
