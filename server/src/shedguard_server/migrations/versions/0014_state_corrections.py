"""判定纠错：state_corrections

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-09

为什么单独一张表：`shedding_states` 记录的是「模型当时说了什么」，是事实；
纠错记录的是「用户说其实是怎样」，是另一种事实。混在一起就再也算不出准确率。

唯一键 `(image_id, owner_id)`：同一用户对同一张图只保留一条，再提交即覆盖
（用户改主意）。
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "state_corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("image_id", sa.String(36), sa.ForeignKey("images.id"), nullable=False),
        sa.Column("owner_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("predicted_state", sa.String(16), nullable=False),
        sa.Column("corrected_state", sa.String(16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("quality_reason", sa.String(16), nullable=True),
        sa.Column("pipeline_signature", sa.String(64), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("created_at_utc", sa.String(40), nullable=False),
        sa.UniqueConstraint(
            "image_id", "owner_id", name="ux_state_corrections_image_owner"
        ),
    )
    op.create_index("ix_state_corrections_image_id", "state_corrections", ["image_id"])
    op.create_index("ix_state_corrections_owner_id", "state_corrections", ["owner_id"])


def downgrade() -> None:
    op.drop_index("ix_state_corrections_owner_id", table_name="state_corrections")
    op.drop_index("ix_state_corrections_image_id", table_name="state_corrections")
    op.drop_table("state_corrections")