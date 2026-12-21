"""第三页照片和文字的匿名点赞。"""
from alembic import op
import sqlalchemy as sa

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "wall_likes",
        sa.Column("submission_id", sa.BigInteger(), sa.ForeignKey("submissions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("token", sa.CHAR(32), primary_key=True),
    )


def downgrade():
    op.drop_table("wall_likes")
