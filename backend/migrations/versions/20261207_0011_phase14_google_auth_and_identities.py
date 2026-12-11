"""Phase 14 — Google OAuth / OIDC identities, account statuses, and single-use challenges.

Revision ID: 20261207_0011
Revises: 20261205_0010
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0011"
down_revision: str | None = "20261205_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _json_type() -> sa.JSON:
    return sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")


def upgrade() -> None:
    # 1. Extend users table for Google-only accounts (nullable password_hash),
    #    lifecycle statuses (active/pending/suspended/disabled), verified email & avatar.
    with op.batch_alter_table("users") as batch_op:
        batch_op.alter_column(
            "password_hash",
            existing_type=sa.String(length=512),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column(
                "email_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )
        batch_op.add_column(
            sa.Column("avatar_url", sa.String(length=1024), nullable=True),
        )
        batch_op.add_column(
            sa.Column(
                "account_status",
                sa.String(length=24),
                nullable=False,
                server_default="active",
            ),
        )
        batch_op.add_column(
            sa.Column("pending_supplier_id", sa.Uuid(as_uuid=True), nullable=True),
        )
        batch_op.create_check_constraint(
            "ck_users_valid_account_status",
            "account_status IN ('active', 'pending', 'suspended', 'disabled')",
        )
        batch_op.create_index("ix_users_account_status", ["account_status"])
        batch_op.create_foreign_key(
            "fk_users_pending_supplier_id",
            "suppliers",
            ["pending_supplier_id"],
            ["id"],
            ondelete="SET NULL",
        )

    # Backfill existing inactive users cleanly to 'disabled'
    op.execute(sa.text("UPDATE users SET account_status = 'disabled' WHERE is_active = false"))

    # 2. External provider identity links (One Google `sub` -> One Verified Kulakan Account)
    op.create_table(
        "user_auth_identities",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column(
            "user_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=320), nullable=True),
        sa.Column(
            "provider_email_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("provider_display_name", sa.String(length=255), nullable=True),
        sa.Column("provider_avatar_url", sa.String(length=1024), nullable=True),
        sa.Column(
            "linked_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_authenticated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("provider IN ('google')", name="ck_user_auth_identities_valid_provider"),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_user_auth_identities_provider_subject",
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            name="uq_user_auth_identities_user_provider",
        ),
    )
    op.create_index("ix_user_auth_identities_user_id", "user_auth_identities", ["user_id"])
    op.create_index(
        "ix_user_auth_identities_provider_email",
        "user_auth_identities",
        ["provider", "provider_email"],
    )

    # 3. Hashed single-use OAuth states, continuation tokens, and ID-token replay protection
    op.create_table(
        "oauth_auth_challenges",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("challenge_type", sa.String(length=32), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("payload_json", _json_type(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "challenge_type IN ('oauth_state', 'google_onboarding', "
            "'google_account_link', 'id_token_jti')",
            name="ck_oauth_auth_challenges_valid_challenge_type",
        ),
    )
    op.create_index(
        "ix_oauth_auth_challenges_challenge_type",
        "oauth_auth_challenges",
        ["challenge_type"],
    )
    op.create_index(
        "ix_oauth_auth_challenges_token_hash",
        "oauth_auth_challenges",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_oauth_auth_challenges_expires_at",
        "oauth_auth_challenges",
        ["expires_at"],
    )
    op.create_index(
        "ix_oauth_auth_challenges_type_expires",
        "oauth_auth_challenges",
        ["challenge_type", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_oauth_auth_challenges_type_expires", table_name="oauth_auth_challenges")
    op.drop_index("ix_oauth_auth_challenges_expires_at", table_name="oauth_auth_challenges")
    op.drop_index("ix_oauth_auth_challenges_token_hash", table_name="oauth_auth_challenges")
    op.drop_index("ix_oauth_auth_challenges_challenge_type", table_name="oauth_auth_challenges")
    op.drop_table("oauth_auth_challenges")

    op.drop_index("ix_user_auth_identities_provider_email", table_name="user_auth_identities")
    op.drop_index("ix_user_auth_identities_user_id", table_name="user_auth_identities")
    op.drop_table("user_auth_identities")

    # Safety: populate placeholder unusable hash before setting NOT NULL during downgrade
    op.execute(
        sa.text(
            "UPDATE users SET password_hash = '!google-only-downgrade-locked' "
            "WHERE password_hash IS NULL"
        )
    )
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_constraint("fk_users_pending_supplier_id", type_="foreignkey")
        batch_op.drop_index("ix_users_account_status")
        batch_op.drop_constraint("ck_users_valid_account_status", type_="check")
        batch_op.drop_column("pending_supplier_id")
        batch_op.drop_column("account_status")
        batch_op.drop_column("avatar_url")
        batch_op.drop_column("email_verified")
        batch_op.alter_column(
            "password_hash",
            existing_type=sa.String(length=512),
            nullable=False,
        )
