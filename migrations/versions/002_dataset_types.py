"""generic dataset types

Revision ID: 002
Revises: 001
Create Date: 2026-11-28 00:00:00.000000

Renames the UVL-only tables and foreign keys to the generic dataset/item
vocabulary, and adds a ``type`` discriminator to datasets and items. Existing
rows are backfilled as ``uvl`` by the server default.
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade():
    # UVL-only table names -> generic names. MariaDB updates the foreign keys
    # that point at the renamed tables automatically.
    op.rename_table("feature_model", "dataset_item")
    op.rename_table("fm_meta_data", "item_meta_data")

    # UVL-only foreign-key columns -> generic names.
    op.alter_column(
        "dataset_item",
        "fm_meta_data_id",
        new_column_name="item_meta_data_id",
        existing_type=sa.Integer(),
        existing_nullable=True,
    )
    op.alter_column(
        "item_meta_data",
        "uvl_filename",
        new_column_name="filename",
        existing_type=sa.String(length=120),
        existing_nullable=False,
    )
    op.alter_column(
        "file",
        "feature_model_id",
        new_column_name="item_id",
        existing_type=sa.Integer(),
        existing_nullable=False,
    )
    op.alter_column(
        "author",
        "fm_meta_data_id",
        new_column_name="item_meta_data_id",
        existing_type=sa.Integer(),
        existing_nullable=True,
    )

    # Type discriminators. Existing rows become UVL datasets/items.
    op.add_column(
        "data_set",
        sa.Column("type", sa.String(length=50), nullable=False, server_default="uvl"),
    )
    op.add_column(
        "dataset_item",
        sa.Column("type", sa.String(length=50), nullable=False, server_default="uvl"),
    )

    # MusicXML-specific extracted metadata. Kept as JSON so the new type can
    # store its payload without another schema migration.
    op.add_column(
        "item_meta_data",
        sa.Column("musicxml_metadata", sa.JSON(), nullable=True),
    )


def downgrade():
    op.drop_column("item_meta_data", "musicxml_metadata")
    op.drop_column("dataset_item", "type")
    op.drop_column("data_set", "type")

    op.alter_column(
        "author",
        "item_meta_data_id",
        new_column_name="fm_meta_data_id",
        existing_type=sa.Integer(),
        existing_nullable=True,
    )
    op.alter_column(
        "file",
        "item_id",
        new_column_name="feature_model_id",
        existing_type=sa.Integer(),
        existing_nullable=False,
    )
    op.alter_column(
        "item_meta_data",
        "filename",
        new_column_name="uvl_filename",
        existing_type=sa.String(length=120),
        existing_nullable=False,
    )
    op.alter_column(
        "dataset_item",
        "item_meta_data_id",
        new_column_name="fm_meta_data_id",
        existing_type=sa.Integer(),
        existing_nullable=True,
    )

    op.rename_table("item_meta_data", "fm_meta_data")
    op.rename_table("dataset_item", "feature_model")
