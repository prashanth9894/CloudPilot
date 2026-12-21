"""Personal ownership and pending workspace invitations."""

import sqlalchemy as sa
from alembic import op

revision = "d4529a3d1101"
down_revision = "5f1341bc7f82"


def upgrade() -> None:
    op.add_column("organizations", sa.Column("personal_owner_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "personal_owner_fk", "organizations", "users", ["personal_owner_id"], ["id"]
    )
    op.create_unique_constraint("one_personal_workspace", "organizations", ["personal_owner_id"])
    op.execute("""
        WITH inserted AS (
          INSERT INTO organizations(id,slug,name,personal_owner_id)
          SELECT gen_random_uuid(), 'personal-' || gen_random_uuid()::text, 'Personal', id
          FROM users
          RETURNING id,personal_owner_id
        )
        INSERT INTO memberships(organization_id,user_id,role)
        SELECT id,personal_owner_id,'owner' FROM inserted
    """)
    op.create_table(
        "invitations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("organization_id", sa.Uuid(), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("recipient_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", "recipient_id"),
        sa.CheckConstraint("role IN ('admin','developer','viewer')", name="invitation_role"),
    )
    op.create_index("ix_invitations_recipient_id", "invitations", ["recipient_id"])


def downgrade() -> None:
    op.drop_table("invitations")
    # Foreign keys intentionally block downgrading personal workspaces with projects.
    op.execute("""DELETE FROM memberships WHERE organization_id IN
       (SELECT id FROM organizations WHERE personal_owner_id IS NOT NULL)""")
    op.execute("DELETE FROM organizations WHERE personal_owner_id IS NOT NULL")
    op.drop_column("organizations", "personal_owner_id")
