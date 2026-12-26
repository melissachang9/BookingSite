"""packages, service groups and the credit ledger

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-07
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def _base_columns() -> list[sa.Column]:
    return [
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def _tenant_column() -> sa.Column:
    return sa.Column("tenant_id", sa.String(length=36), nullable=False)


def upgrade() -> None:
    op.create_table(
        "service_groups",
        _tenant_column(),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("archived_by_user_id", sa.String(length=36), nullable=True),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_service_groups_tenant_id"), "service_groups", ["tenant_id"], unique=False)

    op.create_table(
        "service_group_members",
        _tenant_column(),
        sa.Column("group_id", sa.String(length=36), nullable=False),
        sa.Column("service_id", sa.String(length=36), nullable=False),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["group_id"], ["service_groups.id"]),
        sa.ForeignKeyConstraint(["service_id"], ["services.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_id", "service_id", name="uq_service_group_member"),
    )
    op.create_index(op.f("ix_service_group_members_tenant_id"), "service_group_members", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_service_group_members_group_id"), "service_group_members", ["group_id"], unique=False)
    op.create_index(op.f("ix_service_group_members_service_id"), "service_group_members", ["service_id"], unique=False)

    op.create_table(
        "packages",
        _tenant_column(),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=16), server_default="draft", nullable=False),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_packages_tenant_id"), "packages", ["tenant_id"], unique=False)

    op.create_table(
        "package_versions",
        _tenant_column(),
        sa.Column("package_id", sa.String(length=36), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("price_cents", sa.Integer(), nullable=False),
        sa.Column("compare_at_price_cents", sa.Integer(), nullable=True),
        sa.Column("expiry_months", sa.Integer(), nullable=True),
        sa.Column("deposit_waived", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("card_required", sa.Boolean(), server_default="1", nullable=False),
        sa.Column("min_days_between", sa.Integer(), nullable=True),
        sa.Column("sell_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sell_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("link_only", sa.Boolean(), server_default="0", nullable=False),
        sa.Column("per_client_limit", sa.Integer(), nullable=True),
        sa.Column("frozen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["package_id"], ["packages.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("package_id", "version_number", name="uq_package_version_number"),
    )
    op.create_index(op.f("ix_package_versions_tenant_id"), "package_versions", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_package_versions_package_id"), "package_versions", ["package_id"], unique=False)

    op.create_table(
        "package_version_items",
        _tenant_column(),
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("service_group_id", sa.String(length=36), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("included_add_on_ids", sa.JSON(), nullable=False),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["package_versions.id"]),
        sa.ForeignKeyConstraint(["service_group_id"], ["service_groups.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_package_version_items_tenant_id"), "package_version_items", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_package_version_items_version_id"), "package_version_items", ["version_id"], unique=False)
    op.create_index(op.f("ix_package_version_items_service_group_id"), "package_version_items", ["service_group_id"], unique=False)

    op.create_table(
        "customer_packages",
        _tenant_column(),
        sa.Column("customer_id", sa.String(length=36), nullable=False),
        sa.Column("package_id", sa.String(length=36), nullable=False),
        sa.Column("version_id", sa.String(length=36), nullable=False),
        sa.Column("payment_id", sa.String(length=36), nullable=True),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("sold_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("purchased_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_test", sa.Boolean(), server_default="0", nullable=False),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"]),
        sa.ForeignKeyConstraint(["package_id"], ["packages.id"]),
        sa.ForeignKeyConstraint(["version_id"], ["package_versions.id"]),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_customer_packages_tenant_id"), "customer_packages", ["tenant_id"], unique=False)
    op.create_index(op.f("ix_customer_packages_customer_id"), "customer_packages", ["customer_id"], unique=False)
    op.create_index(op.f("ix_customer_packages_package_id"), "customer_packages", ["package_id"], unique=False)
    op.create_index(op.f("ix_customer_packages_version_id"), "customer_packages", ["version_id"], unique=False)

    op.create_table(
        "credit_events",
        _tenant_column(),
        sa.Column("customer_package_id", sa.String(length=36), nullable=False),
        sa.Column("version_item_id", sa.String(length=36), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("booking_id", sa.String(length=36), nullable=True),
        sa.Column("actor_type", sa.String(length=32), nullable=False),
        sa.Column("actor_id", sa.String(length=36), nullable=True),
        sa.Column("actor_name", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        *_base_columns(),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"]),
        sa.ForeignKeyConstraint(["customer_package_id"], ["customer_packages.id"]),
        sa.ForeignKeyConstraint(["version_item_id"], ["package_version_items.id"]),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_credit_events_tenant_id"), "credit_events", ["tenant_id"], unique=False)
    op.create_index("ix_credit_events_line", "credit_events", ["customer_package_id", "version_item_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_credit_events_line", table_name="credit_events")
    op.drop_index(op.f("ix_credit_events_tenant_id"), table_name="credit_events")
    op.drop_table("credit_events")
    for index in ("version_id", "package_id", "customer_id", "tenant_id"):
        op.drop_index(op.f(f"ix_customer_packages_{index}"), table_name="customer_packages")
    op.drop_table("customer_packages")
    for index in ("service_group_id", "version_id", "tenant_id"):
        op.drop_index(op.f(f"ix_package_version_items_{index}"), table_name="package_version_items")
    op.drop_table("package_version_items")
    for index in ("package_id", "tenant_id"):
        op.drop_index(op.f(f"ix_package_versions_{index}"), table_name="package_versions")
    op.drop_table("package_versions")
    op.drop_index(op.f("ix_packages_tenant_id"), table_name="packages")
    op.drop_table("packages")
    for index in ("service_id", "group_id", "tenant_id"):
        op.drop_index(op.f(f"ix_service_group_members_{index}"), table_name="service_group_members")
    op.drop_table("service_group_members")
    op.drop_index(op.f("ix_service_groups_tenant_id"), table_name="service_groups")
    op.drop_table("service_groups")
