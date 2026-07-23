"""Add source_api/external_id to anime_metadata.

Revision ID: 002
Revises: 001
Create Date: 2026-07-23

Architecture.md §6's authoritative schema always documented these two
columns on anime_metadata (source_api / external_id), but the Phase 1 ORM
model never implemented them — real drift, not a design change. Phase 8
needs external_id to resolve a catalog row to a real MangaDex manga UUID
for chapter/page fetches, so this migration catches the schema up to what
was already documented rather than introducing anything new.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "002"
down_revision: str | None = "001"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Add source_api/external_id columns to anime_metadata.

    Returns: None
    """
    op.add_column(
        "anime_metadata",
        sa.Column("source_api", sa.String(50), nullable=False, server_default="mangadex"),
    )
    op.add_column(
        "anime_metadata",
        sa.Column("external_id", sa.String(100), nullable=True),
    )
    op.create_index("ix_anime_metadata_external_id", "anime_metadata", ["external_id"])


def downgrade() -> None:
    """Drop source_api/external_id columns from anime_metadata.

    Returns: None
    """
    op.drop_index("ix_anime_metadata_external_id", table_name="anime_metadata")
    op.drop_column("anime_metadata", "external_id")
    op.drop_column("anime_metadata", "source_api")
