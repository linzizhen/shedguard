"""蜕完检查：shed_records 增加三项检查结果

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-09

为什么需要：产品闭环的最后一段是「确认」。蜕完之后用户其实要看三件事：
皮是否整张脱落、脚趾有没有残留、有没有卡皮。这些答案现在没地方存，
于是「这次蜕得好不好」随记录一起消失，也没法给下一次提醒提供依据。

三列都可为空：旧记录没有检查过，App 据此判断「还没检查」。
`checked_at_utc` 单独一列而不是复用更新时间的理由：用户可能只改了备注，
那不代表重新做过检查。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("shed_records", sa.Column("check_clean", sa.Boolean(), nullable=True))
    op.add_column("shed_records", sa.Column("check_toes", sa.Boolean(), nullable=True))
    op.add_column("shed_records", sa.Column("check_stuck", sa.Boolean(), nullable=True))
    op.add_column(
        "shed_records", sa.Column("checked_at_utc", sa.String(40), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("shed_records", "checked_at_utc")
    op.drop_column("shed_records", "check_stuck")
    op.drop_column("shed_records", "check_toes")
    op.drop_column("shed_records", "check_clean")