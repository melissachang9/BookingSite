from __future__ import annotations

from datetime import date, datetime, time
from typing import Any, Optional

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, Time, UniqueConstraint, event, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, IdMixin, TimestampMixin


class Tenant(Base, IdMixin, TimestampMixin):
    __tablename__ = "tenants"

    slug: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), nullable=False)
    default_location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), nullable=True)
    branding_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    users: Mapped[list[User]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    customers: Mapped[list[Customer]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    locations: Mapped[list[Location]] = relationship(
        back_populates="tenant",
        cascade="all, delete-orphan",
        foreign_keys="Location.tenant_id",
    )
    services: Mapped[list[Service]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    providers: Mapped[list[Provider]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    bookings: Mapped[list[Booking]] = relationship(back_populates="tenant", cascade="all, delete-orphan")
    booking_drafts: Mapped[list[BookingDraft]] = relationship(back_populates="tenant", cascade="all, delete-orphan")


class User(Base, IdMixin, TimestampMixin):
    __tablename__ = "users"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tenant: Mapped[Tenant] = relationship(back_populates="users")


class UserPermissionOverride(Base, IdMixin, TimestampMixin):
    __tablename__ = "user_permission_overrides"
    __table_args__ = (
        UniqueConstraint("user_id", "permission_key", name="uq_user_permission_override"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    user_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id"), index=True, nullable=False)
    permission_key: Mapped[str] = mapped_column(String(64), nullable=False)
    allowed: Mapped[bool] = mapped_column(Boolean, nullable=False)


class Customer(Base, IdMixin, TimestampMixin):
    __tablename__ = "customers"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    owner_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    wallet_balance_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    acquired_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    source_channel: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    referred_by: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Where the customer first came from. Written once when the customer is created and never changed,
    # so acquisition reports keep the original truth even after later visits come from elsewhere.
    first_touch_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    first_touch_medium: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    first_touch_campaign: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    first_touch_referrer_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    first_touch_landing_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    first_touch_gclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    first_touch_fbclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    first_booking_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    first_booking_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes_history: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    sms_consent: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")
    sms_phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    stripe_customer_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address_street: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address_city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    address_state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    address_zip: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    birthday: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    blocked_from_online_booking: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, server_default="0")

    tenant: Mapped[Tenant] = relationship(back_populates="customers")
    owner: Mapped[Optional["User"]] = relationship(foreign_keys=[owner_user_id])
    bookings: Mapped[list[Booking]] = relationship(back_populates="customer")
    booking_drafts: Mapped[list[BookingDraft]] = relationship(back_populates="customer")
    payments: Mapped[list[Payment]] = relationship(back_populates="customer")
    wallet_transactions: Mapped[list[WalletTransaction]] = relationship(back_populates="customer", cascade="all, delete-orphan")


class WalletTransaction(Base, IdMixin, TimestampMixin):
    """Append-only wallet ledger.  The customer's wallet_balance_cents is the
    sum of all amount_cents rows.  Never mutate wallet_balance_cents directly;
    always create a WalletTransaction and recompute the balance."""

    __tablename__ = "wallet_transactions"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    payment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("payments.id"), nullable=True)

    customer: Mapped[Customer] = relationship(back_populates="wallet_transactions")


class Location(Base, IdMixin, TimestampMixin):
    __tablename__ = "locations"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    time_zone: Mapped[str] = mapped_column(String(100), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    address_line1: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    address_line2: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    postal_code: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Tax charged at this location, as a percent. Services can opt out individually; products always pay the product rate.
    service_tax_rate_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")
    product_tax_rate_percent: Mapped[float] = mapped_column(Float, nullable=False, default=0, server_default="0")

    tenant: Mapped[Tenant] = relationship(back_populates="locations", foreign_keys=[tenant_id])
    provider_links: Mapped[list[ProviderLocation]] = relationship(back_populates="location", cascade="all, delete-orphan")
    service_links: Mapped[list[ServiceLocation]] = relationship(back_populates="location", cascade="all, delete-orphan")
    schedules: Mapped[list[ProviderSchedule]] = relationship(back_populates="location", cascade="all, delete-orphan")


class Service(Base, IdMixin, TimestampMixin):
    __tablename__ = "services"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    setup_buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    cleanup_buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    deposit_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # What one visit costs to deliver (supplies and consumables), for margin reports. Null means not entered.
    cost_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    category_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("service_categories.id"), nullable=True, index=True
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    slug: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    outcome_headline: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    subheadline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    compare_at_price_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    featured_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    value_stack: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    bonuses: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    guarantee_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    social_proof: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    scarcity_hint: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Financing link: NULL follows the category, "on" shows it, "off" hides it, "custom" shows it with financing_url.
    financing_mode: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    financing_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_alt_text: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    before_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    before_image_alt: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    after_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    after_image_alt: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    online_booking_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Whether the business tax rate applies to this service. NULL means "inherit from the category" (default: taxable).
    is_taxable: Mapped[Optional[bool]] = mapped_column(Boolean, default=None, nullable=True)
    # Online booking rules. NULL means "inherit from the service category" (see service_terms.effective_online_booking).
    require_card_on_file: Mapped[Optional[bool]] = mapped_column(Boolean, default=None, nullable=True)
    booking_payment_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # none, partial_percent, partial_flat, full
    booking_payment_value_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    booking_payment_percent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 0-100
    provider_selection_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # client_choice, auto_assign, hide

    tenant: Mapped[Tenant] = relationship(back_populates="services")
    category: Mapped[Optional["ServiceCategory"]] = relationship(back_populates="services", lazy="joined")
    provider_links: Mapped[list[ProviderService]] = relationship(back_populates="service", cascade="all, delete-orphan")
    location_links: Mapped[list[ServiceLocation]] = relationship(back_populates="service", cascade="all, delete-orphan")
    bookings: Mapped[list[Booking]] = relationship(back_populates="service")
    booking_drafts: Mapped[list[BookingDraft]] = relationship(back_populates="service")
    form_attachments: Mapped[list[ServiceFormAttachment]] = relationship(back_populates="service", cascade="all, delete-orphan")
    resource_links: Mapped[list["ServiceResource"]] = relationship(back_populates="service", cascade="all, delete-orphan")
    add_ons: Mapped[list["ServiceAddOn"]] = relationship(
        back_populates="service",
        cascade="all, delete-orphan",
        order_by="ServiceAddOn.sort_order",
    )


class ServiceAddOn(Base, IdMixin, TimestampMixin):
    """An optional extra clients or staff can add to a service, e.g. LED therapy
    for +$40 and +15 minutes."""

    __tablename__ = "service_add_ons"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # What the add-on costs to deliver, for margin reports. Null means not entered.
    cost_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")

    service: Mapped[Service] = relationship(back_populates="add_ons")


class ServiceCategory(Base, IdMixin, TimestampMixin):
    __tablename__ = "service_categories"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")
    slug: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    outcome_headline: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    subheadline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hero_image_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    hero_image_alt: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    value_stack: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    bonuses: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    guarantee_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    social_proof: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    scarcity_hint: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    featured_label: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    meta_description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    faqs: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)
    # Whether the business tax rate applies to services in the category that don't say otherwise (NULL = taxable).
    is_taxable: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # Online booking rules every service in the category inherits unless it sets its own.
    booking_payment_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # none, partial_percent, partial_flat, full
    booking_payment_value_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    booking_payment_percent: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # 0-100
    require_card_on_file: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    provider_selection_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # client_choice, auto_assign, hide
    # Whether services in the category show the studio's financing link unless they say otherwise (NULL = off).
    financing_mode: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # on, off

    services: Mapped[list[Service]] = relationship(back_populates="category")
    form_attachments: Mapped[list["ServiceCategoryFormAttachment"]] = relationship(
        back_populates="category", cascade="all, delete-orphan"
    )


class Provider(Base, IdMixin, TimestampMixin):
    __tablename__ = "providers"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_bookable_online: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, server_default="1")
    booking_slug: Mapped[Optional[str]] = mapped_column(String(100), nullable=True, unique=True)
    compensation_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    compensation_service_percent_bp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compensation_product_percent_bp: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compensation_product_flat_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compensation_hourly_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compensation_flat_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    compensation_sliding_scale: Mapped[Optional[list[dict[str, Any]]]] = mapped_column(JSON, nullable=True)

    tenant: Mapped[Tenant] = relationship(back_populates="providers")
    user: Mapped[Optional[User]] = relationship(foreign_keys=[user_id], lazy="raise_on_sql")
    service_links: Mapped[list[ProviderService]] = relationship(back_populates="provider", cascade="all, delete-orphan")
    location_links: Mapped[list[ProviderLocation]] = relationship(back_populates="provider", cascade="all, delete-orphan")
    schedules: Mapped[list[ProviderSchedule]] = relationship(back_populates="provider", cascade="all, delete-orphan")
    bookings: Mapped[list[Booking]] = relationship(back_populates="provider")
    booking_drafts: Mapped[list[BookingDraft]] = relationship(back_populates="provider")


class ProviderService(Base, IdMixin, TimestampMixin):
    __tablename__ = "provider_services"
    __table_args__ = (UniqueConstraint("provider_id", "service_id", name="uq_provider_service"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    price_cents_override: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    duration_minutes_override: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    deposit_cents_override: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    commission_flat_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    commission_basis_points: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Locations where this provider offers this service. null = all of the
    # provider's locations (backward-compatible default).
    offered_location_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    provider: Mapped[Provider] = relationship(back_populates="service_links")
    service: Mapped[Service] = relationship(back_populates="provider_links")


class ProviderLocation(Base, IdMixin, TimestampMixin):
    __tablename__ = "provider_locations"
    __table_args__ = (UniqueConstraint("provider_id", "location_id", name="uq_provider_location"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    location_id: Mapped[str] = mapped_column(String(36), ForeignKey("locations.id"), index=True, nullable=False)

    provider: Mapped[Provider] = relationship(back_populates="location_links")
    location: Mapped[Location] = relationship(back_populates="provider_links")


class ServiceLocation(Base, IdMixin, TimestampMixin):
    __tablename__ = "service_locations"
    __table_args__ = (UniqueConstraint("service_id", "location_id", name="uq_service_location"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    location_id: Mapped[str] = mapped_column(String(36), ForeignKey("locations.id"), index=True, nullable=False)

    service: Mapped[Service] = relationship(back_populates="location_links")
    location: Mapped[Location] = relationship(back_populates="service_links")


class ServiceResource(Base, IdMixin, TimestampMixin):
    __tablename__ = "service_resources"
    __table_args__ = (UniqueConstraint("service_id", "resource_id", name="uq_service_resource"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), ForeignKey("resources.id"), index=True, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    service: Mapped[Service] = relationship(back_populates="resource_links")
    resource: Mapped[Resource] = relationship(back_populates="service_links")


class ProviderSchedule(Base, IdMixin, TimestampMixin):
    __tablename__ = "provider_schedules"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), index=True, nullable=True)
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    blocked_service_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)

    provider: Mapped[Provider] = relationship(back_populates="schedules")
    location: Mapped[Location] = relationship(back_populates="schedules")


class ProviderTimeOff(Base, IdMixin, TimestampMixin):
    __tablename__ = "provider_time_off"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), index=True, nullable=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    override_type: Mapped[str] = mapped_column(String(32), nullable=False, default="closed", server_default="closed")
    start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    blocked_service_ids: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)


class Booking(Base, IdMixin, TimestampMixin):
    __tablename__ = "bookings"
    __table_args__ = (
        Index("ix_bookings_tenant_starts_at", "tenant_id", "starts_at"),
        Index("ix_bookings_tenant_status_completed_at", "tenant_id", "status", "completed_at"),
        Index("ix_bookings_tenant_provider_starts_at", "tenant_id", "provider_id", "starts_at"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    booking_method: Mapped[str] = mapped_column(String(32), nullable=False)
    deposit_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payment_resolution: Mapped[str] = mapped_column(String(32), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Price and deposit agreed when the booking was made (provider overrides
    # resolved). Null only on bookings created before the snapshot existed,
    # which fall back to the service's current values.
    price_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    deposit_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    canceled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Reporting/attribution facts (null on bookings that predate tracking).
    source_channel: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    # Marketing attribution copied from the draft this booking was made from.
    utm_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_medium: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_campaign: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    referrer_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    landing_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    fbclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # Whether the visitor accepted ad cookies on the booking page (null = never asked / not recorded).
    ad_consent: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    canceled_by: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # staff | customer | system
    cancel_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    no_show_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rescheduled_from_starts_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    reschedule_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    checked_in_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    service_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Tax charged, snapshotted at completion so later rate changes don't rewrite history.
    tax_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # The sale this visit was checked out on (set at completion; null on bookings completed before sales existed).
    sale_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    sale_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_form_reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_appointment_reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    tenant: Mapped[Tenant] = relationship(back_populates="bookings")
    # Loaded with the booking: its tax rates come from here.
    location: Mapped[Optional["Location"]] = relationship(lazy="joined", viewonly=True)
    customer: Mapped[Customer] = relationship(back_populates="bookings")
    service: Mapped[Service] = relationship(back_populates="bookings")
    provider: Mapped[Provider] = relationship(back_populates="bookings")
    payments: Mapped[list[Payment]] = relationship(back_populates="booking")
    payment_events: Mapped[list[BookingPaymentEvent]] = relationship(
        back_populates="booking",
        cascade="all, delete-orphan",
    )
    source_draft: Mapped[Optional[BookingDraft]] = relationship(back_populates="confirmed_booking", uselist=False)
    items: Mapped[list["BookingItem"]] = relationship(
        back_populates="booking",
        cascade="all, delete-orphan",
    )


class BookingItem(Base, IdMixin, TimestampMixin):
    """An extra service/product added to a booking at checkout."""

    __tablename__ = "booking_items"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_id: Mapped[str] = mapped_column(String(36), ForeignKey("bookings.id"), index=True, nullable=False)
    source_service_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("services.id"), nullable=True)
    source_add_on_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("service_add_ons.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    # "service" follows the booking's service for tax; "product" always pays the location's product tax rate.
    kind: Mapped[str] = mapped_column(String(16), nullable=False, default="service", server_default="service")
    # What one unit cost the studio. Only products carry their own; services and add-ons use the catalog cost.
    cost_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    booking: Mapped[Booking] = relationship(back_populates="items")



class BookingPaymentEvent(Base, IdMixin, TimestampMixin):
    __tablename__ = "booking_payment_events"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_id: Mapped[str] = mapped_column(String(36), ForeignKey("bookings.id"), index=True, nullable=False)
    event_kind: Mapped[str] = mapped_column(String(64), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    booking: Mapped[Booking] = relationship(back_populates="payment_events")


class Payment(Base, IdMixin, TimestampMixin):
    __tablename__ = "payments"
    __table_args__ = (
        UniqueConstraint("checkout_session_id", name="uq_payment_checkout_session"),
        # A processor payment can be linked to only one of our payments, ever.
        UniqueConstraint(
            "processor", "processor_merchant_id", "processor_payment_id", name="uq_payment_processor_payment"
        ),
        Index("ix_payments_tenant_status_created_at", "tenant_id", "status", "created_at"),
        Index("ix_payments_booking_id", "booking_id"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_draft_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("booking_drafts.id"), nullable=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    deposit_status: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    tip_cents: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="USD", nullable=False)
    payment_method_type: Mapped[str] = mapped_column(String(32), nullable=False)
    checkout_session_kind: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    checkout_session_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    checkout_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    checkout_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    success_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    cancel_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Receipt/approval number (or card last 4) for payments taken outside our
    # processor, e.g. on an unconnected POS terminal.
    external_reference: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # Which processor took the money and how: stripe | clover, and for Clover
    # device (card present on the Flex) | ecom (customer online) | moto (staff
    # keyed it). Refunds route on these, never on id prefixes.
    processor: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    processor_channel: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    processor_merchant_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    processor_payment_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    card_brand: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    card_last4: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    charge_attempt_key: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    # What was received before any refund reduced `amount_cents` (set on the first refund;
    # null means amount_cents is still the amount received).
    original_amount_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    customer: Mapped[Customer] = relationship(back_populates="payments")
    booking: Mapped[Optional[Booking]] = relationship(back_populates="payments")
    booking_draft: Mapped[Optional[BookingDraft]] = relationship(back_populates="payments")
    events: Mapped[list[PaymentEvent]] = relationship(back_populates="payment", cascade="all, delete-orphan")


class PaymentEvent(Base, IdMixin, TimestampMixin):
    __tablename__ = "payment_events"
    __table_args__ = (Index("ix_payment_events_tenant_kind_occurred_at", "tenant_id", "kind", "occurred_at"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    payment_id: Mapped[str] = mapped_column(String(36), ForeignKey("payments.id"), index=True, nullable=False)
    kind: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    display_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    amount_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stripe_session_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    stripe_payment_intent_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # Processor-neutral counterpart of the stripe_* columns (charge/refund id, decline code).
    processor_reference: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    payment: Mapped[Payment] = relationship(back_populates="events")


class SaleSequence(Base):
    """Last sale number handed out per business (numbers are gap-free and tenant-scoped)."""

    __tablename__ = "sale_sequences"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), primary_key=True)
    last_number: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")


class Sale(Base, IdMixin, TimestampMixin):
    """A completed checkout. Numbered when checkout completes, never edited afterwards.

    Totals are snapshots: later price or tax-rate changes don't rewrite a sale.
    One sale can cover several bookings (group checkout); its lines carry the booking.
    """

    __tablename__ = "sales"
    __table_args__ = (
        UniqueConstraint("tenant_id", "sale_number", name="uq_sale_tenant_number"),
        Index("ix_sales_tenant_completed_at", "tenant_id", "completed_at"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    sale_number: Mapped[int] = mapped_column(Integer, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="completed")
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")
    subtotal_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tax_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tip_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    completed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    lines: Mapped[list["SaleLine"]] = relationship(back_populates="sale", cascade="all, delete-orphan")
    tips: Mapped[list["SaleTip"]] = relationship(back_populates="sale", cascade="all, delete-orphan")
    tenders: Mapped[list["SaleTender"]] = relationship(back_populates="sale", cascade="all, delete-orphan")


class SaleLine(Base, IdMixin, TimestampMixin):
    __tablename__ = "sale_lines"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    sale_id: Mapped[str] = mapped_column(String(36), ForeignKey("sales.id"), index=True, nullable=False)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), index=True, nullable=True)
    # service | add_on | product (gift_card, package and membership arrive with those features)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    # What one unit cost at the time of sale (null when no cost was entered), so margin never rewrites with later cost edits.
    unit_cost_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tax_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Who performed it, for commission and tip sharing.
    provider_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("providers.id"), nullable=True)

    sale: Mapped[Sale] = relationship(back_populates="lines")


class SaleTender(Base, IdMixin, TimestampMixin):
    """A payment applied to a sale. A deposit taken earlier shows up here as a `deposit` tender:
    that is the moment the money held for the client is redeemed."""

    __tablename__ = "sale_tenders"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    sale_id: Mapped[str] = mapped_column(String(36), ForeignKey("sales.id"), index=True, nullable=False)
    payment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("payments.id"), index=True, nullable=True)
    # deposit | wallet | card | cash | external_pos | manual | stripe | <custom method id>
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    tip_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    sale: Mapped[Sale] = relationship(back_populates="tenders")


class SaleTip(Base, IdMixin, TimestampMixin):
    """A provider's share of the tip left on a sale. Shares add up to the sale's tip."""

    __tablename__ = "sale_tips"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    sale_id: Mapped[str] = mapped_column(String(36), ForeignKey("sales.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)

    sale: Mapped[Sale] = relationship(back_populates="tips")


class ProcessorConnection(Base, IdMixin, TimestampMixin):
    """A business's connection to a payment processor (Clover).

    Secrets are stored encrypted (see services/payment_secrets.py) and are never
    returned by any API. One connection per business and processor, and one
    business per processor merchant, so money can't be routed to another tenant.
    """

    __tablename__ = "processor_connections"
    __table_args__ = (
        UniqueConstraint("tenant_id", "processor", name="uq_processor_connection_tenant"),
        Index(
            "uq_processor_connection_merchant",
            "processor",
            "environment",
            "merchant_id",
            unique=True,
            postgresql_where=text("status <> 'disconnected'"),
            sqlite_where=text("status <> 'disconnected'"),
        ),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    processor: Mapped[str] = mapped_column(String(16), nullable=False)
    environment: Mapped[str] = mapped_column(String(16), nullable=False)
    auth_mode: Mapped[str] = mapped_column(String(16), nullable=False)  # oauth | api_keys
    merchant_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    merchant_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    merchant_currency: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)  # connected | needs_reauth | disconnected
    access_token_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    access_token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    refresh_token_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    refresh_token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    ecommerce_private_key_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Public by design (the card form needs it in the browser).
    pakms_public_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    last_refreshed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    connected_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    connected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    disconnected_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    disconnected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class BookingDraft(Base, IdMixin, TimestampMixin):
    __tablename__ = "booking_drafts"
    __table_args__ = (UniqueConstraint("confirmed_booking_id", name="uq_booking_draft_confirmed_booking"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("customers.id"), nullable=True)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), nullable=True)
    confirmed_booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    booking_method: Mapped[str] = mapped_column(String(32), nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    deposit_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    # Marketing attribution captured by the booking page (all null for staff-entered drafts).
    utm_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_medium: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_campaign: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    referrer_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    landing_path: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    gclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    fbclid: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    # Whether the visitor accepted ad cookies on the booking page (null = never asked / not recorded).
    ad_consent: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    # Staff who created the draft from the calendar (null for online bookings).
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    # Staff-only notes; copied to the booking on confirmation, never shown publicly.
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # When staff first asked the customer to pay (payment link sent).
    payment_requested_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the customer first clicked through to the studio's financing page. Applying there does not
    # confirm the booking, so this is how staff can tell the customer is mid-financing.
    financing_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Staff marked this unfinished booking as followed up (who, when, and what came of it).
    follow_up_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    follow_up_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    follow_up_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Staff took this off the follow-up list without following up (not interested, booked another way...).
    dismissed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    dismissed_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    dismissed_reason: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    dismissed_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    tenant: Mapped[Tenant] = relationship(back_populates="booking_drafts")
    location: Mapped[Optional["Location"]] = relationship(lazy="joined", viewonly=True)
    customer: Mapped[Optional[Customer]] = relationship(back_populates="booking_drafts")
    follow_up_by: Mapped[Optional["User"]] = relationship(foreign_keys=[follow_up_by_user_id], viewonly=True)
    dismissed_by: Mapped[Optional["User"]] = relationship(foreign_keys=[dismissed_by_user_id], viewonly=True)
    service: Mapped[Service] = relationship(back_populates="booking_drafts")
    provider: Mapped[Provider] = relationship(back_populates="booking_drafts")
    confirmed_booking: Mapped[Optional[Booking]] = relationship(back_populates="source_draft", uselist=False)
    payments: Mapped[list[Payment]] = relationship(back_populates="booking_draft")
    form_requirements: Mapped[list[BookingDraftFormRequirement]] = relationship(
        back_populates="booking_draft",
        cascade="all, delete-orphan",
    )
    hold: Mapped[Optional[SlotHold]] = relationship(back_populates="booking_draft", cascade="all, delete-orphan", uselist=False)
    intake_plan: Mapped[Optional[BookingDraftIntakePlan]] = relationship(
        back_populates="booking_draft",
        cascade="all, delete-orphan",
        uselist=False,
    )
    add_ons: Mapped[list["BookingDraftAddOn"]] = relationship(
        back_populates="booking_draft",
        cascade="all, delete-orphan",
    )


class BookingDraftAddOn(Base, IdMixin, TimestampMixin):
    """An add-on chosen for a booking draft, with the price and time agreed
    then. Becomes a booking line item when the draft is confirmed."""

    __tablename__ = "booking_draft_add_ons"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_draft_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("booking_drafts.id"), index=True, nullable=False
    )
    add_on_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("service_add_ons.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    booking_draft: Mapped[BookingDraft] = relationship(back_populates="add_ons")


class SlotHold(Base, IdMixin, TimestampMixin):
    __tablename__ = "slot_holds"
    __table_args__ = (
        UniqueConstraint("booking_draft_id", name="uq_slot_hold_draft"),
        UniqueConstraint("provider_id", "starts_at", "ends_at", name="uq_slot_hold_provider_window"),
    )

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    provider_id: Mapped[str] = mapped_column(String(36), ForeignKey("providers.id"), index=True, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    booking_draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("booking_drafts.id"), nullable=False)

    booking_draft: Mapped[BookingDraft] = relationship(back_populates="hold")


class BookingDraftIntakePlan(Base, IdMixin, TimestampMixin):
    __tablename__ = "booking_draft_intake_plans"
    __table_args__ = (UniqueConstraint("booking_draft_id", name="uq_booking_draft_intake_plan_draft"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("booking_drafts.id"), nullable=False)
    completion_timing: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    email_reminder_scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    email_reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sms_reminder_scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sms_reminder_sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    booking_draft: Mapped[BookingDraft] = relationship(back_populates="intake_plan")


class FormDefinition(Base, IdMixin, TimestampMixin):
    __tablename__ = "forms"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_prompt_timing: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    review_required: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    applies_to_all_services: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    versions: Mapped[list[FormVersion]] = relationship(back_populates="form", cascade="all, delete-orphan")
    service_attachments: Mapped[list[ServiceFormAttachment]] = relationship(
        back_populates="form",
        cascade="all, delete-orphan",
    )
    category_attachments: Mapped[list["ServiceCategoryFormAttachment"]] = relationship(
        back_populates="form",
        cascade="all, delete-orphan",
    )
    service_exclusions: Mapped[list["FormServiceExclusion"]] = relationship(
        back_populates="form",
        cascade="all, delete-orphan",
    )


class FormVersion(Base, IdMixin, TimestampMixin):
    __tablename__ = "form_versions"
    __table_args__ = (UniqueConstraint("form_id", "version_number", name="uq_form_version_number"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    schema_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)

    form: Mapped[FormDefinition] = relationship(back_populates="versions")


class ServiceFormAttachment(Base, IdMixin, TimestampMixin):
    __tablename__ = "service_form_attachments"
    __table_args__ = (UniqueConstraint("service_id", "form_version_id", name="uq_service_form_attachment_version"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)
    form_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("form_versions.id"), index=True, nullable=False)
    customer_prompt_timing: Mapped[str] = mapped_column(String(32), nullable=False)

    service: Mapped[Service] = relationship(back_populates="form_attachments")
    form: Mapped[FormDefinition] = relationship(back_populates="service_attachments")
    form_version: Mapped[FormVersion] = relationship()


class ServiceCategoryFormAttachment(Base, IdMixin, TimestampMixin):
    """A form every service in the category requires, in addition to the service's own forms.

    Always resolves to the form's latest version when a booking is started.
    """

    __tablename__ = "service_category_form_attachments"
    __table_args__ = (UniqueConstraint("category_id", "form_id", name="uq_category_form_attachment"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    category_id: Mapped[str] = mapped_column(String(36), ForeignKey("service_categories.id"), index=True, nullable=False)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)

    category: Mapped[ServiceCategory] = relationship(back_populates="form_attachments")
    form: Mapped[FormDefinition] = relationship(back_populates="category_attachments")


class FormServiceExclusion(Base, IdMixin, TimestampMixin):
    """A service that opts out of a form it would otherwise require (via "all services" or its category)."""

    __tablename__ = "form_service_exclusions"
    __table_args__ = (UniqueConstraint("form_id", "service_id", name="uq_form_service_exclusion"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)
    excluded_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    form: Mapped[FormDefinition] = relationship(back_populates="service_exclusions")


class FormResponse(Base, IdMixin, TimestampMixin):
    __tablename__ = "form_responses"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)
    form_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("form_versions.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    booking_draft_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("booking_drafts.id"), nullable=True)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_prompt_timing: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    # Set for internal forms filled in by staff. The name is copied so it survives the account being removed.
    submitted_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    submitted_by_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    form_version: Mapped[FormVersion] = relationship()


class ClientPhoto(Base, IdMixin, TimestampMixin):
    """A before/after or progress photo staff keep on a client's profile.

    Private: the file is only served to signed-in staff with permission. Removing a photo hides it and records
    who removed it and when; the file stays on disk."""

    __tablename__ = "client_photos"
    __table_args__ = (Index("ix_client_photos_tenant_customer", "tenant_id", "customer_id"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    # before | after | other, or a category the business made up (free text, up to 40 characters)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    caption: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    stored_name: Mapped[str] = mapped_column(String(80), nullable=False)
    original_file_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    uploaded_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    uploaded_by_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    deleted_by_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)


class BookingDraftFormRequirement(Base, IdMixin, TimestampMixin):
    __tablename__ = "booking_draft_form_requirements"
    __table_args__ = (UniqueConstraint("booking_draft_id", "form_version_id", name="uq_booking_draft_form_requirement"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_draft_id: Mapped[str] = mapped_column(String(36), ForeignKey("booking_drafts.id"), index=True, nullable=False)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    form_id: Mapped[str] = mapped_column(String(36), ForeignKey("forms.id"), index=True, nullable=False)
    form_version_id: Mapped[str] = mapped_column(String(36), ForeignKey("form_versions.id"), index=True, nullable=False)
    scope: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_prompt_timing: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    satisfied_by_response_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("form_responses.id"), nullable=True)
    draft_answers_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    booking_draft: Mapped[BookingDraft] = relationship(back_populates="form_requirements")
    form_version: Mapped[FormVersion] = relationship()
    satisfied_by_response: Mapped[Optional[FormResponse]] = relationship()


class Resource(Base, IdMixin, TimestampMixin):
    __tablename__ = "resources"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="room")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    location_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("locations.id"), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Units the studio owns (e.g. two LED panels). A room is one unit.
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")

    service_links: Mapped[list[ServiceResource]] = relationship(back_populates="resource", cascade="all, delete-orphan")


class FunnelEvent(Base, IdMixin, TimestampMixin):
    """One step a visitor took on the way to booking, written when it happens.

    Never edited. The marketing attribution of the booking draft is copied onto each event, so conversion by
    source stays correct even if the draft is later changed or removed."""

    __tablename__ = "funnel_events"
    __table_args__ = (Index("ix_funnel_events_tenant_kind_occurred_at", "tenant_id", "kind", "occurred_at"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_draft_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)
    customer_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    # booking_started | contact_details_saved | form_requirement_submitted | financing_started |
    # checkout_session_started | booking_confirmed
    kind: Mapped[str] = mapped_column(String(48), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    booking_method: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    utm_source: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_medium: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    utm_campaign: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    detail_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)


class MarketingSpend(Base, IdMixin, TimestampMixin):
    """Money spent to win customers on one channel over a period (the cost side of CAC).

    Entered by hand today; `source_system` and `external_ref` let an ad-platform import write the same
    rows later. Entries are never deleted: removing one stamps who removed it and when.
    """

    __tablename__ = "marketing_spend"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    channel: Mapped[str] = mapped_column(String(64), nullable=False)
    campaign: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    source_system: Mapped[str] = mapped_column(String(32), nullable=False, default="manual", server_default="manual")
    external_ref: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    removed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)


class ResourceBlock(Base, IdMixin, TimestampMixin):
    """A window when a room or piece of equipment is out of service (maintenance, cleaning, repair).

    Counts as every unit in use, so availability stops offering new bookings in
    the window. Existing bookings are untouched. Blocks are never deleted:
    removing one stamps who removed it and when.
    """

    __tablename__ = "resource_blocks"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), ForeignKey("resources.id"), index=True, nullable=False)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    removed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    removed_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)


class ResourceAllocation(Base, IdMixin, TimestampMixin):
    """Units of a room or piece of equipment reserved for one appointment.

    Created with the booking draft (counted while its slot hold is active) and
    linked to the booking on confirmation (counted while the booking is
    confirmed or completed). The window includes setup and cleanup buffers.
    """

    __tablename__ = "resource_allocations"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    resource_id: Mapped[str] = mapped_column(String(36), ForeignKey("resources.id"), index=True, nullable=False)
    booking_draft_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("booking_drafts.id"), index=True, nullable=True
    )
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), index=True, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditEvent(Base, IdMixin, TimestampMixin):
    """Immutable audit trail for all sensitive mutations.

    Every create/update/delete on tenant-scoped entities should record an
    AuditEvent.  Payments already have PaymentEvent; bookings already have
    BookingPaymentEvent.  This table covers everything else.
    """

    __tablename__ = "audit_events"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    action: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    changes_json: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

class AdPlatformCredential(Base, IdMixin, TimestampMixin):
    """A business's server-side API credential for an ad platform (Meta Conversions API).

    The token is stored encrypted (services/payment_secrets.py) and is never returned by any API.
    """

    __tablename__ = "ad_platform_credentials"
    __table_args__ = (UniqueConstraint("tenant_id", "platform", name="uq_ad_platform_credential_tenant"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)  # meta
    access_token_enc: Mapped[str] = mapped_column(Text, nullable=False)
    # Meta's "Test events" code; while set, events show in Events Manager's test tab, not in live data.
    test_event_code: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    updated_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)


class ConversionEvent(Base, IdMixin, TimestampMixin):
    """One booking conversion queued for an ad platform's server-side API.

    Written in the same transaction that confirms the booking, so it exists exactly when the booking does.
    `event_id` is the booking ID, the same ID the browser pixel sends, so the platform counts it once.
    """

    __tablename__ = "conversion_events"
    __table_args__ = (UniqueConstraint("tenant_id", "booking_id", "platform", name="uq_conversion_event_booking"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    booking_id: Mapped[str] = mapped_column(String(36), ForeignKey("bookings.id"), index=True, nullable=False)
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    event_name: Mapped[str] = mapped_column(String(32), nullable=False)
    event_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")  # pending | sent | failed
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_attempt_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


# ---------------------------------------------------------------------------
# Packages and prepaid credits
# ---------------------------------------------------------------------------


class ServiceGroup(Base, IdMixin, TimestampMixin):
    """A stable name over one or more services. A credit points at a group, so renaming or replacing a service
    never strands the credits people already bought."""

    __tablename__ = "service_groups"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    archived_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    archived_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    members: Mapped[list["ServiceGroupMember"]] = relationship(back_populates="group", cascade="all, delete-orphan")


class ServiceGroupMember(Base, IdMixin, TimestampMixin):
    __tablename__ = "service_group_members"
    __table_args__ = (UniqueConstraint("group_id", "service_id", name="uq_service_group_member"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    group_id: Mapped[str] = mapped_column(String(36), ForeignKey("service_groups.id"), index=True, nullable=False)
    service_id: Mapped[str] = mapped_column(String(36), ForeignKey("services.id"), index=True, nullable=False)

    group: Mapped[ServiceGroup] = relationship(back_populates="members")


class Package(Base, IdMixin, TimestampMixin):
    """Something the business sells that grants credits. The name and description are edited in place; price,
    contents and rules live on versions so a sale never changes what an earlier buyer owns."""

    __tablename__ = "packages"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # draft | selling | stopped
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="draft", server_default="draft")
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    versions: Mapped[list["PackageVersion"]] = relationship(
        back_populates="package", cascade="all, delete-orphan", order_by="PackageVersion.version_number"
    )


class PackageVersion(Base, IdMixin, TimestampMixin):
    """Frozen the moment anyone buys it (`frozen_at`). A change to price, contents or rules after that creates the
    next version instead."""

    __tablename__ = "package_versions"
    __table_args__ = (UniqueConstraint("package_id", "version_number", name="uq_package_version_number"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    package_id: Mapped[str] = mapped_column(String(36), ForeignKey("packages.id"), index=True, nullable=False)
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    compare_at_price_cents: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Months the credits last after purchase; null = never expire.
    expiry_months: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    deposit_waived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    card_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="1")
    min_days_between: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sell_from: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sell_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    link_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    per_client_limit: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    frozen_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    package: Mapped[Package] = relationship(back_populates="versions")
    items: Mapped[list["PackageVersionItem"]] = relationship(back_populates="version", cascade="all, delete-orphan")


class PackageVersionItem(Base, IdMixin, TimestampMixin):
    """One line of a package: `quantity` credits for any service in a group, with the add-ons the credit covers."""

    __tablename__ = "package_version_items"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    version_id: Mapped[str] = mapped_column(String(36), ForeignKey("package_versions.id"), index=True, nullable=False)
    service_group_id: Mapped[str] = mapped_column(String(36), ForeignKey("service_groups.id"), index=True, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    included_add_on_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    version: Mapped[PackageVersion] = relationship(back_populates="items")


class CustomerPackage(Base, IdMixin, TimestampMixin):
    """One purchase of a package version by a client."""

    __tablename__ = "customer_packages"

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_id: Mapped[str] = mapped_column(String(36), ForeignKey("customers.id"), index=True, nullable=False)
    package_id: Mapped[str] = mapped_column(String(36), ForeignKey("packages.id"), index=True, nullable=False)
    version_id: Mapped[str] = mapped_column(String(36), ForeignKey("package_versions.id"), index=True, nullable=False)
    payment_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("payments.id"), nullable=True)
    # staff | storefront
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    sold_by_user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Test purchases stay out of reports and can be voided in one step.
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")

    package: Mapped[Package] = relationship()
    version: Mapped[PackageVersion] = relationship()
    events: Mapped[list["CreditEvent"]] = relationship(back_populates="customer_package")


class CreditEvent(Base, IdMixin, TimestampMixin):
    """Append-only credit ledger, built like WalletTransaction. Credits available on a line are the sum of
    `quantity`: granted +n, reserved -1, released +1, redeemed 0 (the reservation turning into a used visit),
    expired / refunded / voided -(what was left). Corrections are new events, never edits."""

    __tablename__ = "credit_events"
    __table_args__ = (Index("ix_credit_events_line", "customer_package_id", "version_item_id"),)

    tenant_id: Mapped[str] = mapped_column(String(36), ForeignKey("tenants.id"), index=True, nullable=False)
    customer_package_id: Mapped[str] = mapped_column(String(36), ForeignKey("customer_packages.id"), nullable=False)
    version_item_id: Mapped[str] = mapped_column(String(36), ForeignKey("package_version_items.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    booking_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("bookings.id"), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    actor_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    customer_package: Mapped[CustomerPackage] = relationship(back_populates="events")


@event.listens_for(CreditEvent, "before_update")
def _credit_events_are_append_only(*_: Any) -> None:
    raise ValueError("Credit events are append-only. Record a compensating event instead.")


@event.listens_for(CreditEvent, "before_delete")
def _credit_events_cannot_be_deleted(*_: Any) -> None:
    raise ValueError("Credit events are append-only. Record a compensating event instead.")
