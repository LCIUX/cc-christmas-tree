"""initial schema：submissions / media_objects / moderation_events + updated_at 触发器

这是从 backend/migrations/0001_init.sql 平移过来的同一套结构，字段、约束、索引名一字未改。
两处刻意保留的写法：

* `submissions_active_image_key` 是**部分**唯一索引（`where image_sha1 is not null and
  status <> 'rejected'`）——同一张图允许被下架后重新上传，但不允许同时挂两条；
* `moderation_events.submission_id` 是 `on delete set null`：硬删一条提交之后审计链要还在，
  只是指向"这个 id 已经不存在了"。

⚠️ asyncpg 不能用一条 prepared statement 塞多条语句，所以下面每个 op.execute() 都只有
一条命令——触发器函数和 create trigger 因此是分开的两次。

Revision ID: 0001
Revises:
Create Date: 2026-12-10 14:30:00

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "submissions",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("nickname", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("image_sha1", sa.CHAR(40), nullable=True),
        sa.Column("image_width", sa.Integer(), server_default="0", nullable=False),
        sa.Column("image_height", sa.Integer(), server_default="0", nullable=False),
        sa.Column("thumb_width", sa.Integer(), server_default="0", nullable=False),
        sa.Column("thumb_height", sa.Integer(), server_default="0", nullable=False),
        sa.Column("image_bytes", sa.Integer(), server_default="0", nullable=False),
        # 列默认值就是 approved：上传即公开是常态，先审后发是代码里显式选的例外
        sa.Column("status", sa.Text(), server_default="approved", nullable=False),
        sa.Column("reject_reason", sa.Text(), nullable=True),
        sa.Column("source_ip", postgresql.INET(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status in ('pending', 'approved', 'rejected')",
                           name="submissions_status_chk"),
        # 至少要有点东西：只有昵称的空提交没有意义
        sa.CheckConstraint("body is not null or image_sha1 is not null",
                           name="submissions_has_content"),
        sa.PrimaryKeyConstraint("id", name="pk_submissions"),
    )
    op.create_index("submissions_status_id_idx", "submissions",
                    ["status", sa.text("id desc")])
    op.create_index("submissions_created_at_idx", "submissions", [sa.text("created_at desc")])
    op.create_index("submissions_active_image_key", "submissions", ["image_sha1"], unique=True,
                    postgresql_where=sa.text("image_sha1 is not null and status <> 'rejected'"))

    op.create_table(
        "media_objects",
        sa.Column("sha1", sa.CHAR(40), nullable=False),
        sa.Column("bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("refcount", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.PrimaryKeyConstraint("sha1", name="pk_media_objects"),
    )

    op.create_table(
        "moderation_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), nullable=False),
        sa.Column("submission_id", sa.BigInteger(), nullable=True),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("at", sa.DateTime(timezone=True), server_default=sa.text("now()"),
                  nullable=False),
        sa.CheckConstraint("action in ('approve', 'delete', 'reject', 'submit')",
                           name="moderation_action_chk"),
        sa.ForeignKeyConstraint(["submission_id"], ["submissions.id"],
                                name="fk_moderation_events_submission_id_submissions",
                                ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id", name="pk_moderation_events"),
    )
    op.create_index("moderation_events_sub_idx", "moderation_events",
                    ["submission_id", sa.text("id desc")])

    # updated_at 由触发器维护，省得每条 UPDATE 都记得带上（两条语句必须分开，见文件头）
    op.execute(
        "create or replace function touch_updated_at() returns trigger as $$\n"
        "begin\n"
        "    new.updated_at := now();\n"
        "    return new;\n"
        "end;\n"
        "$$ language plpgsql"
    )
    op.execute("create trigger submissions_touch_updated_at "
               "before update on submissions "
               "for each row execute function touch_updated_at()")


def downgrade() -> None:
    op.execute("drop trigger if exists submissions_touch_updated_at on submissions")
    op.execute("drop function if exists touch_updated_at()")
    op.drop_index("moderation_events_sub_idx", table_name="moderation_events")
    op.drop_table("moderation_events")
    op.drop_table("media_objects")
    op.drop_index("submissions_active_image_key", table_name="submissions")
    op.drop_index("submissions_created_at_idx", table_name="submissions")
    op.drop_index("submissions_status_id_idx", table_name="submissions")
    op.drop_table("submissions")
