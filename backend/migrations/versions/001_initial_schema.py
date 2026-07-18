"""Initial schema — all Phase 1 tables.

Revision ID: 001
Revises: (none)
Create Date: 2026-07-18

Tables created:
  - anime_metadata
  - anime_dna         (FK → anime_metadata)
  - reading_status
  - celery_jobs
  - audit_logs

All PKs are UUID (gen_random_uuid() server-side default via pgcrypto).
Timestamps use TIMESTAMPTZ with NOW() defaults.
JSONB columns are used where defined in the ORM models.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Create all initial tables.

    Returns: None
    """
    # ── anime_metadata ─────────────────────────────────────────────────────
    op.create_table(
        "anime_metadata",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("mal_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("title_japanese", sa.String(255), nullable=True),
        sa.Column("synopsis", sa.Text(), nullable=True),
        sa.Column("episode_count", sa.Integer(), nullable=True),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="finished",
            comment="airing | finished | upcoming",
        ),
        sa.Column("cover_url", sa.String(2048), nullable=True),
        sa.Column(
            "dna_ready",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.UniqueConstraint("mal_id", name="uq_anime_metadata_mal_id"),
    )
    op.create_index("ix_anime_metadata_title", "anime_metadata", ["title"])

    # ── anime_dna ──────────────────────────────────────────────────────────
    op.create_table(
        "anime_dna",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "anime_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("anime_metadata.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("frame_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cluster_count", sa.Integer(), nullable=False, server_default="8"),
        sa.Column("centroids_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("style_vector_path", sa.String(2048), nullable=True),
        sa.Column("lora_path", sa.String(2048), nullable=True),
        sa.Column(
            "extraction_model",
            sa.String(100),
            nullable=False,
            server_default="v1",
        ),
        sa.Column("quality_score", sa.Float(), nullable=True),
    )
    op.create_index("ix_anime_dna_anime_id", "anime_dna", ["anime_id"])

    # ── reading_status ─────────────────────────────────────────────────────
    op.create_table(
        "reading_status",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("user_id", sa.String(64), nullable=False),
        sa.Column("manga_id", sa.String(64), nullable=False),
        sa.Column("current_chapter", sa.String(50), nullable=True),
        sa.Column(
            "current_page",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column(
            "colorization_mode",
            sa.String(20),
            nullable=False,
            server_default="auto",
            comment="auto | manual | bw",
        ),
        sa.UniqueConstraint(
            "user_id",
            "manga_id",
            name="uq_reading_status_user_manga",
        ),
    )
    op.create_index("ix_reading_status_user_id", "reading_status", ["user_id"])
    op.create_index("ix_reading_status_manga_id", "reading_status", ["manga_id"])

    # ── celery_jobs ────────────────────────────────────────────────────────
    op.create_table(
        "celery_jobs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("celery_task_id", sa.String(64), nullable=False, unique=True),
        sa.Column("task_name", sa.String(255), nullable=False),
        sa.Column(
            "queue",
            sa.String(30),
            nullable=False,
            server_default="low",
            comment="high | low | extraction | dlq",
        ),
        sa.Column(
            "status",
            sa.String(20),
            nullable=False,
            server_default="pending",
            comment="pending | started | success | failed | revoked",
        ),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("args_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("kwargs_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("result_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("error_msg", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_s", sa.Float(), nullable=True),
    )
    op.create_index("ix_celery_jobs_celery_task_id", "celery_jobs", ["celery_task_id"])
    op.create_index("ix_celery_jobs_task_name", "celery_jobs", ["task_name"])
    op.create_index("ix_celery_jobs_status", "celery_jobs", ["status"])

    # ── audit_logs ─────────────────────────────────────────────────────────
    op.create_table(
        "audit_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("event_type", sa.String(100), nullable=False),
        sa.Column("actor_id", sa.String(64), nullable=True),
        sa.Column("entity_id", sa.String(64), nullable=True),
        sa.Column("entity_type", sa.String(50), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.String(512), nullable=True),
    )
    op.create_index("ix_audit_logs_event_type", "audit_logs", ["event_type"])
    op.create_index("ix_audit_logs_actor_id", "audit_logs", ["actor_id"])


def downgrade() -> None:
    """Drop all initial tables in reverse dependency order.

    Returns: None
    """
    op.drop_table("audit_logs")
    op.drop_table("celery_jobs")
    op.drop_table("reading_status")
    op.drop_table("anime_dna")
    op.drop_table("anime_metadata")
