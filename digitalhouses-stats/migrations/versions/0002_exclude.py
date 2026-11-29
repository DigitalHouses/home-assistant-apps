"""Independent UUIDv8 exclusions for reporting only."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_exclude"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exclude",
        sa.Column("installation_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("comment", sa.Text(), nullable=False, server_default=""),
        sa.CheckConstraint(
            "substring(installation_id::text, 15, 1) = '8' AND "
            "substring(installation_id::text, 20, 1) IN ('8', '9', 'a', 'b')",
            name="ck_exclude_uuid8",
        ),
    )


def downgrade() -> None:
    op.drop_table("exclude")
