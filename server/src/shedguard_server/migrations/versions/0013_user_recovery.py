"""账号找回：users 增加 recovery_hash

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04

为什么需要这一列：匿名令牌只存在手机本地，换机或清缓存就会丢掉对全部数据的
访问权。恢复码是「用户自己保存、服务端只存摘要」的兜底：注册时返回一次明文，
之后用它可以换发新令牌。

- `recovery_hash` 存 sha256(规范化后的恢复码)，绝不存明文。
- 唯一索引：两个账号拿到同一个恢复码的概率可忽略，但真撞了也应该失败而不是
  让找回接口随机命中一个。
- NULL 表示旧账号还没有恢复码；它们仍然可以「生成恢复码」补齐。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("recovery_hash", sa.String(64), nullable=True))
    op.create_index("ux_users_recovery_hash", "users", ["recovery_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ux_users_recovery_hash", table_name="users")
    op.drop_column("users", "recovery_hash")
