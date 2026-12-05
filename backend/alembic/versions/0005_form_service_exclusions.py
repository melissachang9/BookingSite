"""form service exclusions

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-08
"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "form_service_exclusions",
        sa.Column("tenant_id", sa.String(length=36), nullable=False),
        sa.Column("form_id", sa.String(length=36), nullable=False),
        sa.Column("service_id", sa.String(length=36), nullable=False),
        sa.Column("excluded_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["form_id"], ["forms.id"]),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("form_id", "service_id", name="uq_form_service_exclusion"),
    )
    op.create_index(op.f("ix_form_service_exclusions_tenant_id"), "form_service_exclusions", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_form_service_exclusions_form_id"), "form_service_exclusions", ["form_id"], unique=False)
    op.create_index(op.f("ix_form_service_exclusions_service_id"), "form_service_exclusions", ["service_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_form_service_exclusions_service_id"), table_name="form_service_exclusions")
    op.drop_index(op.f("ix_form_service_exclusions_form_id"), table_name="form_service_exclusions")
    op.drop_index(op.f("ix_form_service_exclusions_tenant_id"), table_name="form_service_exclusions")
    op.drop_table("form_service_exclusions")
