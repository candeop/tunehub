"""Store dataset versions and metadata changes.

Revision ID: 004
Revises: 003
"""

import sqlalchemy as sa
from alembic import op

revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("data_set") as batch:
        batch.add_column(sa.Column("major_version", sa.Integer(), server_default="1", nullable=False))
        batch.add_column(sa.Column("minor_version", sa.Integer(), server_default="0", nullable=False))

    op.create_table(
        "dataset_metadata_change",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dataset_id", sa.Integer(), sa.ForeignKey("data_set.id", ondelete="CASCADE"), nullable=False),
        sa.Column("editor_id", sa.Integer(), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.Column("major_version", sa.Integer(), nullable=False),
        sa.Column("minor_version", sa.Integer(), nullable=False),
        sa.Column("changes", sa.JSON(), nullable=False),
        sa.UniqueConstraint("dataset_id", "major_version", "minor_version", name="uq_dataset_metadata_change_version"),
    )


def downgrade():
    op.drop_table("dataset_metadata_change")
    with op.batch_alter_table("data_set") as batch:
        batch.drop_column("minor_version")
        batch.drop_column("major_version")
