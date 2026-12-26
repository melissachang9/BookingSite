from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.http import api_exception
from app.core.security import hash_password, unusable_password_hash
from app.db.models import (
    Booking,
    BookingDraft,
    Location,
    Provider,
    ProviderLocation,
    ProviderSchedule,
    ProviderService,
    ProviderTimeOff,
    Resource,
    Service,
    ServiceCategory,
    FormServiceExclusion,
    ServiceCategoryFormAttachment,
    ServiceFormAttachment,
    ServiceLocation,
    ServiceResource,
    Tenant,
    User,
    UserPermissionOverride,
)
from app.schemas.catalog import (
    CreateLocationRequest,
    CreateServiceRequest,
    CreateTenantRequest,
    CreateTenantResponse,
    CreateTenantUserRequest,
    LocationListResponse,
    TenantUserListResponse,
    TenantUserSummaryResponse,
    LocationSummaryResponse,
    ProviderListResponse,
    ResetTenantUserPasswordRequest,
    ServiceListResponse,
    TenantSummaryResponse,
    UpdateLocationRequest,
    UpdateTenantBrandingRequest,
    UpdateTenantBusinessHoursRequest,
    UpdateTenantBusinessRequest,
    UpdateTenantClientOwnershipRequest,
    UpdateTenantCustomEmailRequest,
    UpdateTenantUserRequest,
    UpdateTenantCreditSettingsRequest,
    UpdateTenantWalletMembershipRequest,
    UpdateTenantSettingsRequest,
    CreateProviderRequest,
    UpdateProviderRequest,
    CreateStaffRequest,
    CreateStaffResponse,
    ProviderSummaryResponse,
    ProviderEarningsSummaryResponse,
    WorkHoursResponse,
    WorkHoursSummary,
    CopyDayRequest,
)
from app.services.audit import record_audit
from app.services.compensation import CompletedService, compute_service_payout
from app.services.presenters import location_to_summary, provider_to_summary, service_to_summary, tenant_to_summary


DEFAULT_BUSINESS_HOURS = {
    "mon": {"open": "09:00", "close": "17:00", "closed": False},
    "tue": {"open": "09:00", "close": "17:00", "closed": False},
    "wed": {"open": "09:00", "close": "17:00", "closed": False},
    "thu": {"open": "09:00", "close": "17:00", "closed": False},
    "fri": {"open": "09:00", "close": "17:00", "closed": False},
    "sat": {"open": "09:00", "close": "17:00", "closed": True},
    "sun": {"open": "09:00", "close": "17:00", "closed": True},
}


DEFAULT_TENANT_SETTINGS = {
    "cancellationWindowHours": 24,
    "refundInsideWindow": False,
    "cancellationRefundMethod": "original_payment",
    "reminderHoursBefore": 24,
    "appointmentReminderHours": 24,
    "appointmentReminderChannels": ["email"],
    "minLeadTimeMinutes": 60,
    "maxAdvanceBookingDays": 45,
    "noShowFeeCents": 5000,
    "autoChargeNoShowFee": False,
    "calendarDisplayStartHour": 9,
    "calendarDisplayEndHour": 19,
    "country": "US",
    "currency": "USD",
    # How long a phone/payment-link hold lasts (Stripe needs >= 30 min links).
    "paymentLinkExpiryMinutes": 30,
    "metaPixelId": None,
    "googleTagId": None,
    "googleConversionLabel": None,
    "smsPhone": None,
    "businessHoursEnabled": False,
    "restrictProvidersToBusinessHours": False,
    "businessHours": deepcopy(DEFAULT_BUSINESS_HOURS),
    "clientOwnershipEnabled": False,
    "onlineBookingOwnerAssignmentEnabled": False,
    "customEmail": {"fromAddress": None, "domain": None, "verified": False},
    "walletEnabled": False,
    "walletExpirationMonths": None,
    "membershipEnabled": False,
    # Prepaid credits (packages and memberships). The no-show fee amount is the business's noShowFeeCents.
    "creditNoShowHandling": "credit_used",
    "membershipRolloverCycles": 0,
    "membershipRolloverCap": None,
    "creditSharing": "off",
}


def _default_branding(payload: CreateTenantRequest) -> dict[str, object]:
    homepage_url = payload.homepage_url.strip() if isinstance(payload.homepage_url, str) and payload.homepage_url.strip() else None
    primary_color = payload.primary_color.strip() if isinstance(payload.primary_color, str) and payload.primary_color.strip() else "#9f5323"
    accent_color = payload.accent_color.strip() if isinstance(payload.accent_color, str) and payload.accent_color.strip() else "#7a3c13"
    return {
        "primaryColor": primary_color,
        "accentColor": accent_color,
        "homepageUrl": homepage_url,
        "serviceCatalogMode": "flat",
        "serviceCategories": [],
        "bookingScreening": {
            "enabled": False,
            "title": "How can we help?",
            "options": [],
        },
        "bookingAd": {
            "enabled": True,
            "headline": f"{payload.name.strip()} online booking",
            "body": "Services will appear here as soon as the launch checklist is completed.",
        },
    }


def tenant_currency(tenant: Tenant) -> str:
    """ISO currency code payments are recorded and charged in for this business."""
    raw = tenant.settings_json.get("currency") if isinstance(tenant.settings_json, dict) else None
    if isinstance(raw, str) and len(raw.strip()) == 3:
        return raw.strip().upper()
    return str(DEFAULT_TENANT_SETTINGS["currency"])


async def get_tenant_by_slug(session: AsyncSession, tenant_slug: str) -> Tenant:
    tenant = await session.scalar(select(Tenant).where(Tenant.slug == tenant_slug))
    if tenant is None:
        raise api_exception(404, "not_found", "Tenant was not found.")
    return tenant


async def get_tenant_summary(session: AsyncSession, tenant_slug: str) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    return tenant_to_summary(tenant)


async def update_tenant_settings(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantSettingsRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})

    start_hour = payload.calendar_display_start_hour if payload.calendar_display_start_hour is not None else current.get("calendarDisplayStartHour", 9)
    end_hour = payload.calendar_display_end_hour if payload.calendar_display_end_hour is not None else current.get("calendarDisplayEndHour", 19)

    if end_hour <= start_hour:
        raise api_exception(422, "validation_error", "Calendar display end hour must be greater than start hour.")

    current["calendarDisplayStartHour"] = start_hour
    current["calendarDisplayEndHour"] = end_hour

    if payload.week_starts_on is not None:
        current["weekStartsOn"] = payload.week_starts_on

    if payload.reminder_hours_before is not None:
        current["reminderHoursBefore"] = payload.reminder_hours_before

    if payload.appointment_reminder_hours is not None:
        current["appointmentReminderHours"] = payload.appointment_reminder_hours

    if payload.appointment_reminder_channels is not None:
        current["appointmentReminderChannels"] = payload.appointment_reminder_channels

    if payload.cancellation_window_hours is not None:
        current["cancellationWindowHours"] = payload.cancellation_window_hours

    if payload.refund_inside_window is not None:
        current["refundInsideWindow"] = payload.refund_inside_window

    if payload.cancellation_refund_method is not None:
        current["cancellationRefundMethod"] = payload.cancellation_refund_method

    if payload.min_lead_time_minutes is not None:
        current["minLeadTimeMinutes"] = payload.min_lead_time_minutes

    if payload.max_advance_booking_days is not None:
        current["maxAdvanceBookingDays"] = payload.max_advance_booking_days


    if payload.no_show_fee_cents is not None:
        current["noShowFeeCents"] = payload.no_show_fee_cents


    if payload.auto_charge_no_show_fee is not None:
        current["autoChargeNoShowFee"] = payload.auto_charge_no_show_fee

    if payload.payment_link_expiry_minutes is not None:
        current["paymentLinkExpiryMinutes"] = payload.payment_link_expiry_minutes

    if payload.meta_pixel_id is not None:
        current["metaPixelId"] = payload.meta_pixel_id or None

    if payload.google_tag_id is not None:
        current["googleTagId"] = payload.google_tag_id or None

    if payload.google_conversion_label is not None:
        current["googleConversionLabel"] = payload.google_conversion_label or None

    if payload.custom_payment_methods is not None:
        current["customPaymentMethods"] = [
            {"id": m.id, "label": m.label} for m in payload.custom_payment_methods
        ]

    tenant.settings_json = current
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


async def update_tenant_business(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantBusinessRequest, actor: User | None = None
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current_settings = dict(tenant.settings_json or {})
    current_branding = dict(tenant.branding_json or {})
    changes: dict[str, dict[str, object]] = {}
    identity_changes: dict[str, dict[str, object]] = {}

    if payload.name is not None:
        new_name = payload.name.strip()
        if new_name != tenant.name:
            identity_changes["name"] = {"from": tenant.name, "to": new_name}
        tenant.name = new_name
    if payload.homepage_url is not None:
        homepage = payload.homepage_url.strip()
        if (homepage or None) != current_branding.get("homepageUrl"):
            identity_changes["homepageUrl"] = {"from": current_branding.get("homepageUrl"), "to": homepage or None}
        current_branding["homepageUrl"] = homepage or None
    if payload.country is not None:
        new_country = payload.country.strip().upper()
        if new_country != current_settings.get("country"):
            identity_changes["country"] = {"from": current_settings.get("country"), "to": new_country}
        current_settings["country"] = new_country
    if payload.currency is not None:
        new_currency = payload.currency.strip().upper()
        old_currency = tenant_currency(tenant)
        if new_currency != old_currency:
            # A connected card processor with another currency is surfaced as a mismatch (and its
            # card features switch off) by the payment capabilities, so the change is allowed here.
            changes["currency"] = {"from": old_currency, "to": new_currency}
        current_settings["currency"] = new_currency
    if payload.timezone is not None:
        new_timezone = payload.timezone.strip()
        if new_timezone != tenant.timezone:
            changes["timezone"] = {"from": tenant.timezone, "to": new_timezone}
            tenant.timezone = new_timezone
    if payload.sms_phone is not None:
        sms = payload.sms_phone.strip()
        if (sms or None) != current_settings.get("smsPhone"):
            identity_changes["smsPhone"] = {"from": current_settings.get("smsPhone"), "to": sms or None}
        current_settings["smsPhone"] = sms or None

    tenant.branding_json = current_branding
    tenant.settings_json = current_settings
    if identity_changes:
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="tenant",
            entity_id=tenant.id,
            action="update_business",
            actor=actor,
            changes=identity_changes,
        )
    if changes:
        # Sensitive: it changes how every time and amount is read. Audited in the same transaction.
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="tenant",
            entity_id=tenant.id,
            action="update_business_regional",
            actor=actor,
            changes=changes,
        )
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


async def update_tenant_branding(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantBrandingRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current_branding = dict(tenant.branding_json or {})

    if payload.logo_url is not None:
        url = payload.logo_url.strip()
        current_branding["logoUrl"] = url or None
    if payload.favicon_url is not None:
        url = payload.favicon_url.strip()
        current_branding["faviconUrl"] = url or None
    if payload.primary_color is not None:
        color = payload.primary_color.strip()
        current_branding["primaryColor"] = color or None
    if payload.accent_color is not None:
        color = payload.accent_color.strip()
        current_branding["accentColor"] = color or None
    if payload.photos is not None:
        current_branding["photos"] = [url.strip() for url in payload.photos]
    if payload.booking_ad is not None:
        current_branding["bookingAd"] = {
            "enabled": payload.booking_ad.enabled,
            "panelColor": payload.booking_ad.panel_color.strip() if payload.booking_ad.panel_color and payload.booking_ad.panel_color.strip() else None,
            "label": payload.booking_ad.label.strip() if payload.booking_ad.label else None,
            "serviceLabel": payload.booking_ad.service_label.strip() if payload.booking_ad.service_label else None,
            "locationLabel": payload.booking_ad.location_label.strip() if payload.booking_ad.location_label else None,
            "headline": payload.booking_ad.headline.strip() if payload.booking_ad.headline else None,
            "body": payload.booking_ad.body.strip() if payload.booking_ad.body else None,
            "imageUrl": payload.booking_ad.image_url.strip() if payload.booking_ad.image_url else None,
            "imageAltText": payload.booking_ad.image_alt_text.strip() if payload.booking_ad.image_alt_text else None,
            "serviceImageUrl": payload.booking_ad.service_image_url.strip() if payload.booking_ad.service_image_url else None,
            "serviceImageAltText": payload.booking_ad.service_image_alt_text.strip() if payload.booking_ad.service_image_alt_text else None,
            "locationImageUrl": payload.booking_ad.location_image_url.strip() if payload.booking_ad.location_image_url else None,
            "locationImageAltText": payload.booking_ad.location_image_alt_text.strip() if payload.booking_ad.location_image_alt_text else None,
            "serviceHeadline": payload.booking_ad.service_headline.strip() if payload.booking_ad.service_headline else None,
            "serviceBody": payload.booking_ad.service_body.strip() if payload.booking_ad.service_body else None,
            "locationHeadline": payload.booking_ad.location_headline.strip() if payload.booking_ad.location_headline else None,
            "locationBody": payload.booking_ad.location_body.strip() if payload.booking_ad.location_body else None,
            "reviewHeadline": payload.booking_ad.review_headline.strip() if payload.booking_ad.review_headline else None,
            "reviewBody": payload.booking_ad.review_body.strip() if payload.booking_ad.review_body else None,
        }
    if payload.financing is not None:
        current_branding["financing"] = {
            "enabled": payload.financing.enabled,
            "buttonText": payload.financing.button_text.strip() if payload.financing.button_text and payload.financing.button_text.strip() else None,
            "linkUrl": payload.financing.link_url.strip() if payload.financing.link_url and payload.financing.link_url.strip() else None,
            "months": payload.financing.months,
            "aprLabel": payload.financing.apr_label.strip() if payload.financing.apr_label and payload.financing.apr_label.strip() else None,
            "disclosure": payload.financing.disclosure.strip() if payload.financing.disclosure and payload.financing.disclosure.strip() else None,
            "termsUrl": payload.financing.terms_url.strip() if payload.financing.terms_url and payload.financing.terms_url.strip() else None,
        }

    tenant.branding_json = current_branding
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


async def update_tenant_client_ownership(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantClientOwnershipRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})

    if payload.client_ownership_enabled is not None:
        current["clientOwnershipEnabled"] = payload.client_ownership_enabled
    if payload.online_booking_owner_assignment_enabled is not None:
        current["onlineBookingOwnerAssignmentEnabled"] = payload.online_booking_owner_assignment_enabled

    tenant.settings_json = current
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


async def update_tenant_wallet_membership(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantWalletMembershipRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})

    fields_set = payload.model_fields_set
    if "walletEnabled" in fields_set or "wallet_enabled" in fields_set:
        current["walletEnabled"] = bool(payload.wallet_enabled)
    if "walletExpirationMonths" in fields_set or "wallet_expiration_months" in fields_set:
        current["walletExpirationMonths"] = payload.wallet_expiration_months
    if "membershipEnabled" in fields_set or "membership_enabled" in fields_set:
        current["membershipEnabled"] = bool(payload.membership_enabled)

    tenant.settings_json = current
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


async def update_tenant_credit_settings(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantCreditSettingsRequest, actor: User | None = None
) -> TenantSummaryResponse:
    """The three business-wide rules every package and membership reads: what a no-show does to a credit,
    whether unused membership credits roll over, and whether credits can be shared."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})
    fields_set = payload.model_fields_set
    changes: dict[str, dict[str, object]] = {}

    def apply(key: str, field: str, value: object) -> None:
        if field not in fields_set:
            return
        old = current.get(key, DEFAULT_TENANT_SETTINGS[key])
        if old != value:
            changes[key] = {"from": old, "to": value}
        current[key] = value

    apply("creditNoShowHandling", "credit_no_show_handling", payload.credit_no_show_handling)
    apply("membershipRolloverCycles", "membership_rollover_cycles", payload.membership_rollover_cycles)
    apply("membershipRolloverCap", "membership_rollover_cap", payload.membership_rollover_cap)
    apply("creditSharing", "credit_sharing", payload.credit_sharing)

    tenant.settings_json = current
    if changes:
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="tenant",
            entity_id=tenant.id,
            action="update_credit_settings",
            actor=actor,
            changes=changes,
        )
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


def _normalize_optional_str(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped if stripped else None


async def update_tenant_custom_email(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantCustomEmailRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})
    current_email = dict(current.get("customEmail") or {"fromAddress": None, "domain": None, "verified": False})

    if "fromAddress" in payload.model_fields_set or payload.from_address is not None:
        current_email["fromAddress"] = _normalize_optional_str(payload.from_address)
    if "domain" in payload.model_fields_set or payload.domain is not None:
        current_email["domain"] = _normalize_optional_str(payload.domain)
    # Verification is always false until a real verification flow exists.
    current_email["verified"] = False

    current["customEmail"] = current_email
    tenant.settings_json = current
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


def build_email_dns_records(domain: str | None) -> list[dict[str, str]]:
    if not domain:
        return []
    return [
        {"type": "CNAME", "host": f"booking._domainkey.{domain}", "value": "dkim.bookingsoftware.email"},
        {"type": "TXT", "host": domain, "value": "v=spf1 include:bookingsoftware.email ~all"},
        {"type": "TXT", "host": f"_dmarc.{domain}", "value": "v=DMARC1; p=none; rua=mailto:dmarc@bookingsoftware.email"},
    ]


async def get_tenant_email_dns(session: AsyncSession, tenant_slug: str) -> dict[str, object]:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    settings = tenant.settings_json or {}
    custom_email = settings.get("customEmail") or {}
    domain = custom_email.get("domain")
    return {
        "domain": domain,
        "records": build_email_dns_records(domain),
        "verified": bool(custom_email.get("verified", False)),
    }


async def update_tenant_business_hours(
    session: AsyncSession, tenant_slug: str, payload: UpdateTenantBusinessHoursRequest
) -> TenantSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    current = dict(tenant.settings_json or {})

    if payload.business_hours_enabled is not None:
        current["businessHoursEnabled"] = payload.business_hours_enabled
    if payload.restrict_providers_to_business_hours is not None:
        current["restrictProvidersToBusinessHours"] = payload.restrict_providers_to_business_hours
    if payload.business_hours is not None:
        hours: dict[str, dict[str, object]] = {}
        for day_key in ("mon", "tue", "wed", "thu", "fri", "sat", "sun"):
            entry = getattr(payload.business_hours, day_key)
            hours[day_key] = {
                "open": entry.open,
                "close": entry.close,
                "closed": entry.closed,
            }
        current["businessHours"] = hours

    tenant.settings_json = current
    await session.commit()
    await session.refresh(tenant)
    return tenant_to_summary(tenant)


# Top-level storefront pages. A business using one of these as its address would hide that page.
RESERVED_TENANT_SLUGS = frozenset({"terms", "privacy", "cancel", "forms", "api", "admin", "app", "login", "static", "health"})


async def create_tenant_account(session: AsyncSession, payload: CreateTenantRequest) -> CreateTenantResponse:
    normalized_slug = payload.slug.strip().lower()
    normalized_email = payload.owner_email.strip().lower()

    if normalized_slug in RESERVED_TENANT_SLUGS:
        raise api_exception(409, "conflict", "That address is reserved. Choose a different one.")

    existing_tenant_id = await session.scalar(select(Tenant.id).where(Tenant.slug == normalized_slug))
    if existing_tenant_id is not None:
        raise api_exception(409, "conflict", "A tenant with this slug already exists.")

    existing_user_id = await session.scalar(select(User.id).where(User.email == normalized_email))
    if existing_user_id is not None:
        raise api_exception(409, "conflict", "A user with this email already exists.")

    initial_settings = deepcopy(DEFAULT_TENANT_SETTINGS)
    if payload.cancellation_window_hours is not None:
        initial_settings["cancellationWindowHours"] = payload.cancellation_window_hours
    if payload.cancellation_refund_method is not None:
        initial_settings["cancellationRefundMethod"] = payload.cancellation_refund_method
    tenant = Tenant(
        slug=normalized_slug,
        name=payload.name.strip(),
        timezone=payload.timezone.strip(),
        branding_json=_default_branding(payload),
        settings_json=initial_settings,
    )
    session.add(tenant)
    await session.flush()

    location = Location(
        tenant_id=tenant.id,
        name=payload.location_name.strip(),
        time_zone=tenant.timezone,
        is_active=True,
    )
    session.add(location)
    await session.flush()

    tenant.default_location_id = location.id
    owner = User(
        tenant_id=tenant.id,
        email=normalized_email,
        name=payload.owner_name.strip(),
        role="owner",
        password_hash=hash_password(payload.owner_password),
        is_active=True,
    )
    session.add(owner)
    await session.commit()

    return CreateTenantResponse(
        tenant=tenant_to_summary(tenant),
        owner_email=owner.email,
        location_id=location.id,
    )


async def list_tenant_services(session: AsyncSession, tenant_slug: str) -> ServiceListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    services = (
        await session.scalars(
            select(Service)
            .options(selectinload(Service.location_links), selectinload(Service.form_attachments))
            .where(Service.tenant_id == tenant.id, Service.is_active.is_(True))
            .order_by(Service.sort_order.asc(), Service.created_at.asc())
        )
    ).all()
    return ServiceListResponse(services=[service_to_summary(service, tenant) for service in services])


async def create_tenant_service(
    session: AsyncSession,
    tenant_slug: str,
    payload: CreateServiceRequest,
):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    requested_location_ids = list(dict.fromkeys(payload.location_ids))

    existing_service_id = await session.scalar(
        select(Service.id).where(
            Service.tenant_id == tenant.id,
            func.lower(Service.name) == payload.name.strip().lower(),
        )
    )
    if existing_service_id is not None:
        raise api_exception(409, "conflict", "A service with this name already exists for the tenant.")

    locations = (
        await session.scalars(
            select(Location)
            .where(
                Location.tenant_id == tenant.id,
                Location.is_active.is_(True),
                Location.id.in_(requested_location_ids),
            )
            .order_by(Location.created_at.asc())
        )
    ).all()
    found_location_ids = {location.id for location in locations}
    missing_location_ids = [location_id for location_id in requested_location_ids if location_id not in found_location_ids]
    if missing_location_ids:
        raise api_exception(404, "not_found", "One or more locations were not found for this tenant.")

    category = None
    if payload.category_id is not None:
        category = await _load_category_for_tenant(session, tenant.id, payload.category_id)
    payment_mode = payload.booking_payment_mode or None
    payment_value = payload.booking_payment_value_cents
    if payment_mode is None and payload.deposit_cents > 0:
        # A plain deposit is stored as an explicit fixed payment, so it survives later category rules.
        payment_mode, payment_value = "partial_flat", payload.deposit_cents
    if payment_mode == "partial_flat" and payment_value is None:
        raise api_exception(422, "validation_error", "Enter the fixed amount to collect when booking.")
    service = Service(
        tenant_id=tenant.id,
        name=payload.name.strip(),
        description=payload.description.strip() if isinstance(payload.description, str) and payload.description.strip() else None,
        duration_minutes=payload.duration_minutes,
        setup_buffer_minutes=payload.setup_buffer_minutes,
        cleanup_buffer_minutes=payload.cleanup_buffer_minutes,
        price_cents=payload.price_cents,
        deposit_cents=payload.deposit_cents,
        is_active=payload.is_active,
        category_id=category.id if category is not None else None,
        online_booking_description=payload.online_booking_description.strip() if isinstance(payload.online_booking_description, str) and payload.online_booking_description.strip() else None,
        require_card_on_file=payload.require_card_on_file,
        is_taxable=payload.is_taxable,
        booking_payment_mode=payment_mode,
        booking_payment_value_cents=payment_value,
        booking_payment_percent=payload.booking_payment_percent,
        provider_selection_mode=getattr(payload, "provider_selection_mode", None),
    )
    service.location_links = [
        ServiceLocation(tenant_id=tenant.id, location_id=location_id)
        for location_id in requested_location_ids
    ]
    service.slug = await _ensure_unique_service_slug(
        session, tenant.id, getattr(payload, "slug", None), service.name
    )
    service.category = category
    session.add(service)
    await session.commit()
    return service_to_summary(service, tenant)


async def list_tenant_locations(session: AsyncSession, tenant_slug: str) -> LocationListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    locations = (
        await session.scalars(
            select(Location)
            .where(Location.tenant_id == tenant.id, Location.is_active.is_(True))
            .order_by(Location.created_at.asc())
        )
    ).all()
    return LocationListResponse(locations=[location_to_summary(location) for location in locations])


async def list_tenant_locations_admin(session: AsyncSession, tenant_slug: str) -> LocationListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    locations = (
        await session.scalars(
            select(Location)
            .where(Location.tenant_id == tenant.id)
            .order_by(Location.created_at.asc())
        )
    ).all()
    return LocationListResponse(locations=[location_to_summary(location) for location in locations])


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


async def create_tenant_location(
    session: AsyncSession, tenant_slug: str, payload: CreateLocationRequest
) -> LocationSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    name = payload.name.strip()
    existing_id = await session.scalar(
        select(Location.id).where(
            Location.tenant_id == tenant.id,
            func.lower(Location.name) == name.lower(),
        )
    )
    if existing_id is not None:
        raise api_exception(409, "conflict", "A location with this name already exists for the tenant.")
    location = Location(
        tenant_id=tenant.id,
        name=name,
        time_zone=payload.time_zone.strip(),
        is_active=True,
        address_line1=_normalize_optional_text(payload.address_line1),
        address_line2=_normalize_optional_text(payload.address_line2),
        city=_normalize_optional_text(payload.city),
        state=_normalize_optional_text(payload.state),
        postal_code=_normalize_optional_text(payload.postal_code),
        phone=_normalize_optional_text(payload.phone),
        service_tax_rate_percent=payload.service_tax_rate_percent,
        product_tax_rate_percent=payload.product_tax_rate_percent,
    )
    session.add(location)
    await session.commit()
    await session.refresh(location)
    return location_to_summary(location)


async def update_tenant_location(
    session: AsyncSession,
    tenant_slug: str,
    location_id: str,
    payload: UpdateLocationRequest,
) -> LocationSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    location = await session.scalar(
        select(Location).where(Location.tenant_id == tenant.id, Location.id == location_id)
    )
    if location is None:
        raise api_exception(404, "not_found", "Location was not found for this tenant.")

    if payload.name is not None:
        name = payload.name.strip()
        duplicate_id = await session.scalar(
            select(Location.id).where(
                Location.tenant_id == tenant.id,
                Location.id != location.id,
                func.lower(Location.name) == name.lower(),
            )
        )
        if duplicate_id is not None:
            raise api_exception(409, "conflict", "A location with this name already exists for the tenant.")
        location.name = name
    if payload.time_zone is not None:
        location.time_zone = payload.time_zone.strip()
    if payload.address_line1 is not None:
        location.address_line1 = _normalize_optional_text(payload.address_line1)
    if payload.address_line2 is not None:
        location.address_line2 = _normalize_optional_text(payload.address_line2)
    if payload.city is not None:
        location.city = _normalize_optional_text(payload.city)
    if payload.state is not None:
        location.state = _normalize_optional_text(payload.state)
    if payload.postal_code is not None:
        location.postal_code = _normalize_optional_text(payload.postal_code)
    if payload.phone is not None:
        location.phone = _normalize_optional_text(payload.phone)
    if payload.service_tax_rate_percent is not None:
        location.service_tax_rate_percent = payload.service_tax_rate_percent
    if payload.product_tax_rate_percent is not None:
        location.product_tax_rate_percent = payload.product_tax_rate_percent
    if payload.is_active is not None:
        if not payload.is_active and tenant.default_location_id == location.id:
            raise api_exception(
                409,
                "conflict",
                "Cannot deactivate the default location. Set a different default first.",
            )
        location.is_active = payload.is_active

    await session.commit()
    await session.refresh(location)
    return location_to_summary(location)


async def deactivate_tenant_location(
    session: AsyncSession, tenant_slug: str, location_id: str
) -> LocationSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    location = await session.scalar(
        select(Location).where(Location.tenant_id == tenant.id, Location.id == location_id)
    )
    if location is None:
        raise api_exception(404, "not_found", "Location was not found for this tenant.")
    if tenant.default_location_id == location.id:
        raise api_exception(
            409,
            "conflict",
            "Cannot deactivate the default location. Set a different default first.",
        )
    location.is_active = False
    await session.commit()
    await session.refresh(location)
    return location_to_summary(location)


async def list_service_providers(
    session: AsyncSession,
    tenant_slug: str,
    service_id: str,
    location_id: str | None = None,
) -> ProviderListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await session.scalar(
        select(Service)
        .options(selectinload(Service.provider_links), selectinload(Service.location_links))
        .where(Service.tenant_id == tenant.id, Service.id == service_id, Service.is_active.is_(True))
    )
    if service is None:
        raise api_exception(404, "not_found", "Service was not found for this tenant.")

    provider_ids = [link.provider_id for link in service.provider_links]
    if not provider_ids:
        return ProviderListResponse(providers=[])

    service_location_ids = {link.location_id for link in service.location_links}
    if location_id is not None and location_id not in service_location_ids:
        raise api_exception(404, "not_found", "Location was not found for this service.")

    target_location_ids = {location_id} if location_id is not None else service_location_ids
    providers = (
        await session.scalars(
            select(Provider)
            .options(selectinload(Provider.location_links), selectinload(Provider.service_links), selectinload(Provider.user))
            .where(Provider.tenant_id == tenant.id, Provider.id.in_(provider_ids), Provider.is_active.is_(True))
            .order_by(Provider.created_at.asc())
        )
    ).all()
    compatible_providers = [
        provider
        for provider in providers
        if any(link.location_id in target_location_ids for link in provider.location_links)
    ]
    return ProviderListResponse(providers=[provider_to_summary(provider, tenant) for provider in compatible_providers])

async def list_tenant_users(session: AsyncSession, tenant_slug: str) -> "TenantUserListResponse":
    tenant = await get_tenant_by_slug(session, tenant_slug)
    users = (
        await session.scalars(
            select(User)
            .where(User.tenant_id == tenant.id)
            .order_by(User.created_at.asc())
        )
    ).all()
    return TenantUserListResponse(
        users=[_user_to_summary(user) for user in users]
    )


def _user_to_summary(user: User) -> TenantUserSummaryResponse:
    return TenantUserSummaryResponse(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role,
        is_active=user.is_active,
        created_at=user.created_at,
        phone=user.phone,
        avatar_url=user.avatar_url,
    )


async def _get_tenant_user(session: AsyncSession, tenant_id: str, user_id: str) -> User:
    user = (
        await session.scalars(
            select(User).where(User.id == user_id, User.tenant_id == tenant_id)
        )
    ).one_or_none()
    if user is None:
        raise api_exception(status_code=404, code="user_not_found", message="User not found.")
    return user


async def _count_active_owners(session: AsyncSession, tenant_id: str) -> int:
    return int(
        (
            await session.scalar(
                select(func.count())
                .select_from(User)
                .where(
                    User.tenant_id == tenant_id,
                    User.role == "owner",
                    User.is_active == True,  # noqa: E712
                )
            )
        )
        or 0
    )


async def create_tenant_user(
    session: AsyncSession,
    tenant_slug: str,
    payload: CreateTenantUserRequest,
) -> TenantUserSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    existing = (
        await session.scalars(select(User).where(func.lower(User.email) == payload.email.lower()))
    ).one_or_none()
    if existing is not None:
        raise api_exception(
            status_code=409,
            code="email_already_registered",
            message="A user with that email already exists.",
        )
    user = User(
        tenant_id=tenant.id,
        email=payload.email,
        name=payload.name.strip(),
        role=payload.role,
        password_hash=hash_password(payload.initial_password) if payload.initial_password else unusable_password_hash(),
        is_active=True,
        phone=payload.phone,
        avatar_url=payload.avatar_url,
    )
    session.add(user)
    await session.flush()
    await session.commit()
    await session.refresh(user)
    return _user_to_summary(user)


async def update_tenant_user(
    session: AsyncSession,
    tenant_slug: str,
    user_id: str,
    payload: UpdateTenantUserRequest,
) -> TenantUserSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    user = await _get_tenant_user(session, tenant.id, user_id)

    new_role = payload.role if payload.role is not None else user.role
    new_active = payload.is_active if payload.is_active is not None else user.is_active

    # Last-active-owner guard: prevent demotion or deactivation if it would leave
    # the tenant with zero active owners.
    if user.role == "owner" and user.is_active and (new_role != "owner" or new_active is False):
        active_owners = await _count_active_owners(session, tenant.id)
        if active_owners <= 1:
            raise api_exception(
                status_code=409,
                code="last_active_owner",
                message="At least one active owner is required.",
            )

    if payload.name is not None:
        user.name = payload.name.strip()
    if payload.role is not None:
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active
    if payload.phone is not None:
        user.phone = _normalize_optional_text(payload.phone)
    if payload.avatar_url is not None:
        user.avatar_url = _normalize_optional_text(payload.avatar_url)

    await session.commit()
    await session.refresh(user)
    return _user_to_summary(user)


async def reset_tenant_user_password(
    session: AsyncSession,
    tenant_slug: str,
    user_id: str,
    payload: ResetTenantUserPasswordRequest,
) -> TenantUserSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    user = await _get_tenant_user(session, tenant.id, user_id)
    user.password_hash = hash_password(payload.new_password)
    await session.commit()
    await session.refresh(user)
    return _user_to_summary(user)


# === Phase B: Providers CRUD + Staff combo ===


async def _load_provider_with_links(session: AsyncSession, provider_id: str, tenant_id: str) -> Provider:
    provider = await session.scalar(
        select(Provider)
        .options(selectinload(Provider.service_links), selectinload(Provider.location_links), selectinload(Provider.user))
        .where(Provider.id == provider_id, Provider.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    if provider is None:
        raise api_exception(404, "provider_not_found", "Provider not found.")
    return provider


async def _validate_tenant_user_link(session: AsyncSession, tenant_id: str, user_id: str | None) -> None:
    if not user_id:
        return
    user = await session.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
    if user is None:
        raise api_exception(400, "invalid_user", "Linked user does not belong to this tenant.")


async def _validate_tenant_locations(session: AsyncSession, tenant_id: str, location_ids: list[str]) -> None:
    if not location_ids:
        return
    found = (
        await session.scalars(
            select(Location.id).where(Location.tenant_id == tenant_id, Location.id.in_(location_ids))
        )
    ).all()
    if set(found) != set(location_ids):
        raise api_exception(400, "invalid_locations", "One or more locations are invalid for this tenant.")


async def _validate_tenant_services(session: AsyncSession, tenant_id: str, service_ids: list[str]) -> None:
    if not service_ids:
        return
    found = (
        await session.scalars(
            select(Service.id).where(Service.tenant_id == tenant_id, Service.id.in_(service_ids))
        )
    ).all()
    if set(found) != set(service_ids):
        raise api_exception(400, "invalid_services", "One or more services are invalid for this tenant.")


async def list_tenant_providers_admin(
    session: AsyncSession, tenant_slug: str
) -> ProviderListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    providers = (
        await session.scalars(
            select(Provider)
            .options(
                selectinload(Provider.service_links),
                selectinload(Provider.location_links),
                selectinload(Provider.user),
            )
            .where(Provider.tenant_id == tenant.id)
            .order_by(Provider.created_at.asc())
        )
    ).all()
    return ProviderListResponse(providers=[provider_to_summary(p, tenant) for p in providers])


async def create_tenant_provider(
    session: AsyncSession, tenant_slug: str, payload: CreateProviderRequest
) -> ProviderSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    await _validate_tenant_user_link(session, tenant.id, payload.user_id)
    await _validate_tenant_locations(session, tenant.id, payload.location_ids)
    await _validate_tenant_services(session, tenant.id, payload.service_ids)

    provider = Provider(
        tenant_id=tenant.id,
        user_id=payload.user_id,
        name=payload.name.strip(),
        email=payload.email,
        is_active=True,
        is_bookable_online=payload.is_bookable_online,
    )
    session.add(provider)
    await session.flush()
    for location_id in payload.location_ids:
        session.add(ProviderLocation(tenant_id=tenant.id, provider_id=provider.id, location_id=location_id))
    for service_id in payload.service_ids:
        session.add(ProviderService(tenant_id=tenant.id, provider_id=provider.id, service_id=service_id))
    await session.commit()
    provider = await _load_provider_with_links(session, provider.id, tenant.id)
    return provider_to_summary(provider, tenant)


async def update_tenant_provider(
    session: AsyncSession, tenant_slug: str, provider_id: str, payload: UpdateProviderRequest
) -> ProviderSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    if payload.user_id is not None:
        await _validate_tenant_user_link(session, tenant.id, payload.user_id or None)
        provider.user_id = payload.user_id or None
    if payload.name is not None:
        provider.name = payload.name.strip()
    if payload.email is not None:
        provider.email = payload.email or None
    if payload.is_active is not None:
        provider.is_active = payload.is_active
    if payload.is_bookable_online is not None:
        provider.is_bookable_online = payload.is_bookable_online
    if payload.booking_slug is not None:
        slug = payload.booking_slug.strip().lower()
        if slug and not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
            raise api_exception(422, "validation_error", "Use letters, numbers and single hyphens only.")
        if slug:
            # Links are unique across the platform; don't say whose it is.
            taken = await session.scalar(
                select(Provider.id).where(Provider.booking_slug == slug, Provider.id != provider.id)
            )
            if taken is not None:
                raise api_exception(409, "conflict", "That booking link is already taken. Try another.")
        provider.booking_slug = slug or None

    if payload.description is not None or payload.availability_label is not None:
        branding = dict(tenant.branding_json or {})
        profiles = dict(branding.get("providerProfiles") or {})
        existing = profiles.get(provider.id)
        profile = dict(existing) if isinstance(existing, dict) else {}
        if payload.description is not None:
            cleaned = payload.description.strip()
            profile["description"] = cleaned or None
        if payload.availability_label is not None:
            cleaned = payload.availability_label.strip()
            profile["availabilityLabel"] = cleaned or None
        profiles[provider.id] = profile
        branding["providerProfiles"] = profiles
        tenant.branding_json = branding

    if payload.location_ids is not None:
        await _validate_tenant_locations(session, tenant.id, payload.location_ids)
        existing = {link.location_id: link for link in provider.location_links}
        wanted = set(payload.location_ids)
        for loc_id, link in list(existing.items()):
            if loc_id not in wanted:
                await session.delete(link)
        for loc_id in wanted - set(existing.keys()):
            session.add(ProviderLocation(tenant_id=tenant.id, provider_id=provider.id, location_id=loc_id))

    if payload.service_ids is not None:
        await _validate_tenant_services(session, tenant.id, payload.service_ids)
        existing = {link.service_id: link for link in provider.service_links}
        wanted = set(payload.service_ids)
        for svc_id, link in list(existing.items()):
            if svc_id not in wanted:
                await session.delete(link)
        for svc_id in wanted - set(existing.keys()):
            session.add(ProviderService(tenant_id=tenant.id, provider_id=provider.id, service_id=svc_id))

    if payload.service_locations is not None:
        # Flush first so service rows added above exist, then set the per-service
        # offered locations. All of the provider's locations selected -> null
        # (meaning "everywhere"); a subset is stored explicitly.
        await session.flush()
        service_links = {
            link.service_id: link
            for link in (
                await session.scalars(
                    select(ProviderService).where(
                        ProviderService.tenant_id == tenant.id,
                        ProviderService.provider_id == provider.id,
                    )
                )
            ).all()
        }
        valid_location_ids = set(
            (
                await session.scalars(
                    select(ProviderLocation.location_id).where(
                        ProviderLocation.tenant_id == tenant.id,
                        ProviderLocation.provider_id == provider.id,
                    )
                )
            ).all()
        )
        for svc_id, requested in payload.service_locations.items():
            link = service_links.get(svc_id)
            if link is None:
                continue
            filtered = [lid for lid in requested if lid in valid_location_ids]
            link.offered_location_ids = None if set(filtered) == valid_location_ids else filtered

    await session.commit()
    provider = await _load_provider_with_links(session, provider.id, tenant.id)
    return provider_to_summary(provider, tenant)


async def deactivate_tenant_provider(
    session: AsyncSession, tenant_slug: str, provider_id: str
) -> ProviderSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    provider.is_active = False
    await session.commit()
    provider = await _load_provider_with_links(session, provider.id, tenant.id)
    return provider_to_summary(provider, tenant)


async def get_provider_by_slug(
    session: AsyncSession, tenant_slug: str, provider_slug: str
) -> ProviderSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await session.scalar(
        select(Provider)
        .options(
            selectinload(Provider.service_links),
            selectinload(Provider.location_links),
        )
        .where(
            Provider.tenant_id == tenant.id,
            Provider.booking_slug == provider_slug,
            Provider.is_active.is_(True),
        )
    )
    if provider is None:
        raise api_exception(404, "not_found", "Provider was not found for this tenant.")
    return provider_to_summary(provider, tenant)


async def update_provider_compensation(
    session: AsyncSession, tenant_slug: str, provider_id: str, payload
) -> ProviderSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    if payload.compensation_mode is not None:
        provider.compensation_mode = payload.compensation_mode or None
    if payload.compensation_service_percent_bp is not None:
        provider.compensation_service_percent_bp = payload.compensation_service_percent_bp or None
    if payload.compensation_product_percent_bp is not None:
        provider.compensation_product_percent_bp = payload.compensation_product_percent_bp or None
    if payload.compensation_product_flat_cents is not None:
        provider.compensation_product_flat_cents = payload.compensation_product_flat_cents or None
    if payload.compensation_hourly_cents is not None:
        provider.compensation_hourly_cents = payload.compensation_hourly_cents or None
    if payload.compensation_flat_cents is not None:
        provider.compensation_flat_cents = payload.compensation_flat_cents or None
    if payload.compensation_sliding_scale is not None:
        provider.compensation_sliding_scale = [t.model_dump() for t in payload.compensation_sliding_scale] if payload.compensation_sliding_scale else None

    await session.commit()
    provider = await _load_provider_with_links(session, provider.id, tenant.id)
    return provider_to_summary(provider, tenant)


async def get_provider_earnings_summary(
    session: AsyncSession, tenant_slug: str, provider_id: str
) -> ProviderEarningsSummaryResponse:
    """Real, computed month-to-date earnings for a provider: treatment revenue,
    how many completed bookings used a per-service commission override, and
    the resulting payout under the provider's current compensation mode.
    There is no retail/product-sales concept in this system yet, so the
    retail figures are always zero rather than fabricated."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    # Revenue is what each booking was sold at (provider overrides included);
    # older bookings without a price snapshot fall back to the service price.
    rows = (
        await session.execute(
            select(
                Booking.service_id,
                func.coalesce(Booking.price_cents, Service.price_cents),
                Booking.starts_at,
                Booking.ends_at,
            )
            .join(Service, Service.id == Booking.service_id)
            .where(
                Booking.tenant_id == tenant.id,
                Booking.provider_id == provider.id,
                Booking.status == "completed",
                Booking.completed_at >= month_start,
            )
        )
    ).all()

    result = compute_service_payout(
        provider,
        [
            CompletedService(
                service_id=service_id,
                price_cents=price_cents,
                minutes=max(0, round((ends_at - starts_at).total_seconds() / 60)),
            )
            for service_id, price_cents, starts_at, ends_at in rows
        ],
    )
    treatment_revenue_cents = result.treatment_revenue_cents
    override_bookings_count = result.override_bookings_count
    service_payout_cents = result.service_payout_cents

    return ProviderEarningsSummaryResponse(
        month_label=now.strftime("%B"),
        treatment_revenue_cents=treatment_revenue_cents,
        retail_revenue_cents=0,
        override_bookings_count=override_bookings_count,
        service_payout_cents=service_payout_cents,
        product_payout_cents=0,
        total_payout_cents=service_payout_cents,
    )


async def create_tenant_staff(
    session: AsyncSession, tenant_slug: str, payload: CreateStaffRequest
) -> CreateStaffResponse:
    """Create a user and (optionally) a linked provider in a single transaction."""
    tenant = await get_tenant_by_slug(session, tenant_slug)

    existing = (
        await session.scalars(select(User).where(func.lower(User.email) == payload.email.lower()))
    ).one_or_none()
    if existing is not None:
        raise api_exception(409, "email_already_registered", "A user with that email already exists.")

    if payload.provider is not None:
        await _validate_tenant_locations(session, tenant.id, payload.provider.location_ids)
        await _validate_tenant_services(session, tenant.id, payload.provider.service_ids)

    user = User(
        tenant_id=tenant.id,
        email=payload.email,
        name=payload.name.strip(),
        role=payload.role,
        password_hash=hash_password(payload.initial_password) if payload.initial_password else unusable_password_hash(),
        is_active=True,
        phone=payload.phone,
        avatar_url=payload.avatar_url,
    )
    session.add(user)
    await session.flush()

    provider_summary: ProviderSummaryResponse | None = None
    if payload.provider is not None:
        provider = Provider(
            tenant_id=tenant.id,
            user_id=user.id,
            name=payload.name.strip(),
            email=payload.email,
            is_active=True,
            is_bookable_online=payload.provider.is_bookable_online,
        )
        session.add(provider)
        await session.flush()
        for location_id in payload.provider.location_ids:
            session.add(ProviderLocation(tenant_id=tenant.id, provider_id=provider.id, location_id=location_id))
        for service_id in payload.provider.service_ids:
            session.add(ProviderService(tenant_id=tenant.id, provider_id=provider.id, service_id=service_id))
        await session.commit()
        provider = await _load_provider_with_links(session, provider.id, tenant.id)
        provider_summary = provider_to_summary(provider, tenant)
    else:
        await session.commit()

    await session.refresh(user)
    return CreateStaffResponse(user=_user_to_summary(user), provider=provider_summary)



# === Phase C: Provider weekly schedule ===

from datetime import time as _time

from app.schemas.catalog import (
    ProviderScheduleEntryResponse,
    ProviderScheduleResponse,
    ReplaceProviderScheduleRequest,
)


def _format_time(value: _time) -> str:
    return f"{value.hour:02d}:{value.minute:02d}"


def _parse_time(value: str) -> _time:
    hour, minute = value.split(":")
    return _time(hour=int(hour), minute=int(minute))


def _time_to_minutes(value: _time) -> int:
    return value.hour * 60 + value.minute
_WEEKDAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _build_schedule_conflict_warnings(
    tenant, schedule_rows
):
    """Generate conflict warnings when provider schedules fall outside business hours."""
    settings = tenant.settings_json or {}
    business_hours_enabled = settings.get("businessHoursEnabled", False)
    restrict = settings.get("restrictProvidersToBusinessHours", False)
    business_hours = settings.get("businessHours", {})

    if not business_hours_enabled:
        return []

    warnings = []
    active_rows = [r for r in schedule_rows if r.is_active]

    for row in active_rows:
        day_key = _WEEKDAY_KEYS[row.weekday] if 0 <= row.weekday <= 6 else None
        if day_key is None:
            continue

        day_config = business_hours.get(day_key, {})
        if not isinstance(day_config, dict):
            continue

        if day_config.get("closed", False):
            warnings.append({
                "type": "day_closed",
                "weekday": row.weekday,
                "message": f"Business is closed on {day_key.capitalize()} but provider has active hours.",
            })
            continue

        open_str = str(day_config.get("open", "00:00"))
        close_str = str(day_config.get("close", "23:59"))
        try:
            bh_open = _parse_time(open_str)
            bh_close = _parse_time(close_str)
        except (ValueError, TypeError):
            continue

        if restrict:
            if row.start_time < bh_open or row.end_time > bh_close:
                warnings.append({
                    "type": "outside_business_hours",
                    "weekday": row.weekday,
                    "message": (
                        f"Provider hours ({_format_time(row.start_time)}-{_format_time(row.end_time)}) "
                        f"fall outside business hours ({_format_time(bh_open)}-{_format_time(bh_close)}) "
                        f"on {day_key.capitalize()}."
                    ),
                })

    return warnings
async def _load_provider_schedule(
    session: AsyncSession, provider_id: str, tenant_id: str
) -> list[ProviderSchedule]:
    rows = await session.scalars(
        select(ProviderSchedule)
        .where(
            ProviderSchedule.provider_id == provider_id,
            ProviderSchedule.tenant_id == tenant_id,
        )
        .order_by(ProviderSchedule.weekday, ProviderSchedule.start_time)
    )
    return list(rows.all())


def _schedule_to_response(provider_id: str, rows: list[ProviderSchedule]) -> ProviderScheduleResponse:
    return ProviderScheduleResponse(
        provider_id=provider_id,
        entries=[
            ProviderScheduleEntryResponse(
                id=row.id,
                weekday=row.weekday,
                location_id=row.location_id,
                start_time=_format_time(row.start_time),
                end_time=_format_time(row.end_time),
                is_active=row.is_active,
                blocked_service_ids=row.blocked_service_ids,
            )
            for row in rows
        ],
    )


async def get_tenant_provider_schedule(
    session: AsyncSession, tenant_slug: str, provider_id: str
) -> ProviderScheduleResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    rows = await _load_provider_schedule(session, provider.id, tenant.id)
    return _schedule_to_response(provider.id, rows)


async def replace_tenant_provider_schedule(
    session: AsyncSession,
    tenant_slug: str,
    provider_id: str,
    payload: ReplaceProviderScheduleRequest,
) -> ProviderScheduleResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    # Validate each entry's location if provided
    if payload.entries:
        tenant_location_ids = set(
            (await session.scalars(
                select(Location.id).where(Location.tenant_id == tenant.id)
            )).all()
        )
        provider_location_ids = {link.location_id for link in provider.location_links}
        for entry in payload.entries:
            if entry.location_id is not None:
                if entry.location_id not in tenant_location_ids:
                    raise api_exception(
                        422,
                        "invalid_location",
                        f"Location {entry.location_id} does not belong to this tenant.",
                    )
                if entry.location_id not in provider_location_ids:
                    raise api_exception(
                        422,
                        "invalid_location",
                        "Provider is not assigned to that location.",
                    )

    # Replace semantics: delete existing rows for the same location scope, insert new set
    scope_location_id = payload.location_id if payload.location_id is not None else (payload.entries[0].location_id if payload.entries else None)
    existing = await _load_provider_schedule(session, provider.id, tenant.id)
    for row in existing:
        if scope_location_id is None:
            # "Both locations" selected: delete all rows for this provider
            await session.delete(row)
        elif row.location_id == scope_location_id:
            await session.delete(row)
    await session.flush()
    for entry in payload.entries:
        session.add(
            ProviderSchedule(
                tenant_id=tenant.id,
                provider_id=provider.id,
                location_id=entry.location_id,
                weekday=entry.weekday,
                start_time=_parse_time(entry.start_time),
                end_time=_parse_time(entry.end_time),
                is_active=entry.is_active,
                blocked_service_ids=entry.blocked_service_ids,
            )
        )
    await session.commit()

    rows = await _load_provider_schedule(session, provider.id, tenant.id)
    return _schedule_to_response(provider.id, rows)


async def get_tenant_work_hours(
    session: AsyncSession, tenant_slug: str, provider_id: str, location_id: str | None = None
) -> WorkHoursResponse:
    """Get full work hours config with summary stats."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    # Regular hours — filter by exact location scope
    schedule_query = select(ProviderSchedule).where(
        ProviderSchedule.provider_id == provider.id,
        ProviderSchedule.tenant_id == tenant.id,
    )
    if location_id is not None:
        schedule_query = schedule_query.where(ProviderSchedule.location_id == location_id)
    else:
        schedule_query = schedule_query.where(ProviderSchedule.location_id.is_(None))
    schedule_rows = (await session.scalars(schedule_query.order_by(ProviderSchedule.weekday, ProviderSchedule.start_time))).all()

    # Date overrides
    today = datetime.now(timezone.utc).date()
    overrides_query = select(ProviderTimeOff).where(
        ProviderTimeOff.provider_id == provider.id,
        ProviderTimeOff.tenant_id == tenant.id,
    )
    if location_id is not None:
        overrides_query = overrides_query.where(ProviderTimeOff.location_id == location_id)
    else:
        overrides_query = overrides_query.where(ProviderTimeOff.location_id.is_(None))
    override_rows = (await session.scalars(overrides_query.order_by(ProviderTimeOff.starts_at.asc()))).all()

    # Summary
    active_rows = [r for r in schedule_rows if r.is_active]
    hours_per_week = sum(
        (_time_to_minutes(r.end_time) - _time_to_minutes(r.start_time)) / 60.0
        for r in active_rows
    )
    working_days = len({r.weekday for r in active_rows})
    upcoming_overrides_count = sum(1 for r in override_rows if r.ends_at.date() >= today)

    # Conflict warnings: check schedule entries against business hours
    warnings = _build_schedule_conflict_warnings(tenant, schedule_rows)

    return WorkHoursResponse(
        provider_id=provider.id,
        location_id=location_id,
        regular_hours=[
            ProviderScheduleEntryResponse(
                id=r.id,
                weekday=r.weekday,
                location_id=r.location_id,
                start_time=_format_time(r.start_time),
                end_time=_format_time(r.end_time),
                is_active=r.is_active,
                blocked_service_ids=r.blocked_service_ids,
            )
            for r in schedule_rows
        ],
        date_overrides=[_time_off_to_response(r) for r in override_rows],
        summary=WorkHoursSummary(
            hours_per_week=round(hours_per_week, 1),
            working_days=working_days,
            upcoming_overrides_count=upcoming_overrides_count,
        ),
        warnings=warnings,
    )


async def copy_provider_day(
    session: AsyncSession, tenant_slug: str, provider_id: str, payload: CopyDayRequest
) -> WorkHoursResponse:
    """Copy shifts from source day to target days."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)

    # Get source day shifts
    source_query = select(ProviderSchedule).where(
        ProviderSchedule.provider_id == provider.id,
        ProviderSchedule.tenant_id == tenant.id,
        ProviderSchedule.weekday == payload.source_day,
    )
    if payload.location_id is not None:
        source_query = source_query.where(ProviderSchedule.location_id == payload.location_id)
    else:
        source_query = source_query.where(ProviderSchedule.location_id.is_(None))
    source_rows = (await session.scalars(source_query)).all()

    # Delete existing target day shifts
    for target_day in payload.target_days:
        target_query = select(ProviderSchedule).where(
            ProviderSchedule.provider_id == provider.id,
            ProviderSchedule.tenant_id == tenant.id,
            ProviderSchedule.weekday == target_day,
        )
        if payload.location_id is not None:
            target_query = target_query.where(ProviderSchedule.location_id == payload.location_id)
        else:
            target_query = target_query.where(ProviderSchedule.location_id.is_(None))
        target_rows = (await session.scalars(target_query)).all()
        for row in target_rows:
            await session.delete(row)

    await session.flush()

    # Insert copies
    for target_day in payload.target_days:
        for src in source_rows:
            session.add(
                ProviderSchedule(
                    tenant_id=tenant.id,
                    provider_id=provider.id,
                    location_id=src.location_id,
                    weekday=target_day,
                    start_time=src.start_time,
                    end_time=src.end_time,
                    is_active=src.is_active,
                    blocked_service_ids=src.blocked_service_ids,
                )
            )

    await session.commit()
    return await get_tenant_work_hours(session, tenant_slug, provider_id, payload.location_id)


# ---------------------------------------------------------------------------
# Phase D: Provider time off
# ---------------------------------------------------------------------------

from app.schemas.catalog import (  # noqa: E402
    CreateProviderTimeOffRequest,
    ProviderTimeOffListResponse,
    ProviderTimeOffResponse,
)


def _time_off_to_response(row: ProviderTimeOff) -> ProviderTimeOffResponse:
    return ProviderTimeOffResponse(
        id=row.id,
        provider_id=row.provider_id,
        location_id=row.location_id,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        reason=row.reason,
        override_type=row.override_type,
        start_time=_format_time(row.start_time) if row.start_time else None,
        end_time=_format_time(row.end_time) if row.end_time else None,
        blocked_service_ids=row.blocked_service_ids,
    )


async def list_tenant_provider_time_off(
    session: AsyncSession, tenant_slug: str, provider_id: str
) -> ProviderTimeOffListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    rows = (
        await session.scalars(
            select(ProviderTimeOff)
            .where(
                ProviderTimeOff.tenant_id == tenant.id,
                ProviderTimeOff.provider_id == provider.id,
            )
            .order_by(ProviderTimeOff.starts_at.asc())
        )
    ).all()
    return ProviderTimeOffListResponse(items=[_time_off_to_response(row) for row in rows])


async def create_tenant_provider_time_off(
    session: AsyncSession,
    tenant_slug: str,
    provider_id: str,
    payload: CreateProviderTimeOffRequest,
) -> ProviderTimeOffResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    row = ProviderTimeOff(
        tenant_id=tenant.id,
        provider_id=provider.id,
        location_id=payload.location_id,
        starts_at=payload.starts_at,
        ends_at=payload.ends_at,
        reason=payload.reason,
        override_type=payload.override_type,
        start_time=_parse_time(payload.start_time) if payload.start_time else None,
        end_time=_parse_time(payload.end_time) if payload.end_time else None,
        blocked_service_ids=payload.blocked_service_ids,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _time_off_to_response(row)


async def update_tenant_provider_time_off(
    session: AsyncSession,
    tenant_slug: str,
    provider_id: str,
    time_off_id: str,
    payload: UpdateProviderTimeOffRequest,
) -> ProviderTimeOffResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    row = await session.scalar(
        select(ProviderTimeOff).where(
            ProviderTimeOff.id == time_off_id,
            ProviderTimeOff.tenant_id == tenant.id,
            ProviderTimeOff.provider_id == provider.id,
        )
    )
    if row is None:
        raise api_exception(404, "not_found", "Time off entry was not found.")
    if payload.starts_at is not None:
        row.starts_at = payload.starts_at
    if payload.ends_at is not None:
        row.ends_at = payload.ends_at
    if payload.reason is not None:
        row.reason = payload.reason
    if payload.override_type is not None:
        row.override_type = payload.override_type
    if payload.start_time is not None:
        row.start_time = _parse_time(payload.start_time)
    if payload.end_time is not None:
        row.end_time = _parse_time(payload.end_time)
    if payload.location_id is not None:
        row.location_id = payload.location_id
    if payload.blocked_service_ids is not None:
        row.blocked_service_ids = payload.blocked_service_ids
    await session.commit()
    await session.refresh(row)
    return _time_off_to_response(row)


async def delete_tenant_provider_time_off(
    session: AsyncSession,
    tenant_slug: str,
    provider_id: str,
    time_off_id: str,
) -> None:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = await _load_provider_with_links(session, provider_id, tenant.id)
    row = await session.scalar(
        select(ProviderTimeOff).where(
            ProviderTimeOff.id == time_off_id,
            ProviderTimeOff.tenant_id == tenant.id,
            ProviderTimeOff.provider_id == provider.id,
        )
    )
    if row is None:
        raise api_exception(404, "not_found", "Time off entry was not found.")
    await session.delete(row)
    await session.commit()


# ---------------------------------------------------------------------------
# Per-user permission overrides (Phase E)
# ---------------------------------------------------------------------------


async def get_tenant_user_permissions(
    session: AsyncSession,
    tenant_slug: str,
    user_id: str,
):
    from app.schemas.auth import (
        PermissionGrantResponse,
        UserPermissionOverrideEntry,
        UserPermissionsResponse,
    )
    from app.services.auth import (
        ALL_PERMISSION_KEYS,
        ROLE_PERMISSION_ALLOWLIST,
        _apply_overrides,
    )

    tenant = await get_tenant_by_slug(session, tenant_slug)
    user = await _get_tenant_user(session, tenant.id, user_id)

    override_rows = (
        await session.scalars(
            select(UserPermissionOverride)
            .where(UserPermissionOverride.user_id == user.id)
            .order_by(UserPermissionOverride.permission_key.asc())
        )
    ).all()
    overrides_map = {row.permission_key: row.allowed for row in override_rows}

    if user.role == "owner":
        effective = [
            PermissionGrantResponse(key=key, allowed=True) for key in ALL_PERMISSION_KEYS
        ]
    else:
        effective = _apply_overrides(user.role, overrides_map)

    role_defaults = sorted(ROLE_PERMISSION_ALLOWLIST.get(user.role, set()))

    return UserPermissionsResponse(
        user_id=user.id,
        role=user.role,
        role_defaults=role_defaults,
        overrides=[
            UserPermissionOverrideEntry(key=row.permission_key, allowed=row.allowed)
            for row in override_rows
        ],
        effective=effective,
    )


async def replace_tenant_user_permissions(
    session: AsyncSession,
    tenant_slug: str,
    user_id: str,
    payload,
):
    from app.services.auth import ALL_PERMISSION_KEYS

    tenant = await get_tenant_by_slug(session, tenant_slug)
    user = await _get_tenant_user(session, tenant.id, user_id)

    if user.role == "owner":
        raise api_exception(
            status_code=409,
            code="owner_permissions_locked",
            message="Owner permissions cannot be customized.",
        )

    valid_keys = set(ALL_PERMISSION_KEYS)
    seen: set[str] = set()
    cleaned: list[tuple[str, bool]] = []
    for entry in payload.overrides:
        key = entry.key.strip()
        if key not in valid_keys:
            raise api_exception(
                status_code=422,
                code="invalid_permission_key",
                message=f"Unknown permission key: {entry.key}",
            )
        if key in seen:
            raise api_exception(
                status_code=422,
                code="duplicate_permission_override",
                message=f"Duplicate override for permission: {key}",
            )
        seen.add(key)
        cleaned.append((key, bool(entry.allowed)))

    existing = (
        await session.scalars(
            select(UserPermissionOverride).where(UserPermissionOverride.user_id == user.id)
        )
    ).all()
    for row in existing:
        await session.delete(row)
    await session.flush()

    for key, allowed in cleaned:
        session.add(
            UserPermissionOverride(
                tenant_id=tenant.id,
                user_id=user.id,
                permission_key=key,
                allowed=allowed,
            )
        )
    await session.commit()
    return await get_tenant_user_permissions(session, tenant_slug, user_id)


# ---------------------------------------------------------------------------
# Phase G: Service categories, reorder, duplicate, per-provider variants,
# service update
# ---------------------------------------------------------------------------


async def _load_service_for_tenant(session: AsyncSession, tenant_id: str, service_id: str) -> Service:
    service = (
        await session.scalars(
            select(Service)
            .options(selectinload(Service.location_links), selectinload(Service.provider_links))
            .where(Service.id == service_id, Service.tenant_id == tenant_id)
        )
    ).one_or_none()
    if service is None:
        raise api_exception(status_code=404, code="service_not_found", message="Service not found.")
    return service


async def _load_category_for_tenant(
    session: AsyncSession, tenant_id: str, category_id: str
) -> ServiceCategory:
    category = (
        await session.scalars(
            select(ServiceCategory).where(
                ServiceCategory.id == category_id, ServiceCategory.tenant_id == tenant_id
            )
        )
    ).one_or_none()
    if category is None:
        raise api_exception(
            status_code=404, code="service_category_not_found", message="Service category not found."
        )
    return category


def _category_to_summary(category: ServiceCategory, form_ids: list[str] | None = None):
    from app.schemas.catalog import (
        CategoryFaqItem,
        ServiceCategorySummaryResponse,
        SocialProof,
        ValueStackItem,
    )

    return ServiceCategorySummaryResponse(
        id=category.id,
        tenant_id=category.tenant_id,
        created_at=category.created_at,
        updated_at=category.updated_at,
        name=category.name,
        sort_order=category.sort_order,
        is_active=category.is_active,
        slug=category.slug,
        outcome_headline=category.outcome_headline,
        subheadline=category.subheadline,
        hero_image_url=category.hero_image_url,
        hero_image_alt=category.hero_image_alt,
        value_stack=[ValueStackItem(**item) for item in (category.value_stack or [])],
        bonuses=[ValueStackItem(**item) for item in (category.bonuses or [])],
        guarantee_text=category.guarantee_text,
        social_proof=SocialProof(**category.social_proof) if category.social_proof else None,
        scarcity_hint=category.scarcity_hint,
        featured_label=category.featured_label,
        meta_description=category.meta_description,
        faqs=[CategoryFaqItem(**item) for item in (category.faqs or [])],
        booking_payment_mode=category.booking_payment_mode,
        booking_payment_value_cents=category.booking_payment_value_cents,
        booking_payment_percent=category.booking_payment_percent,
        require_card_on_file=category.require_card_on_file,
        provider_selection_mode=category.provider_selection_mode,
        financing_mode=category.financing_mode,
        is_taxable=category.is_taxable,
        form_ids=form_ids or [],
    )


async def _category_form_ids(session: AsyncSession, tenant_id: str, category_ids: list[str]) -> dict[str, list[str]]:
    """Forms each category requires, keyed by category id."""
    result: dict[str, list[str]] = {category_id: [] for category_id in category_ids}
    if not category_ids:
        return result
    rows = (
        await session.execute(
            select(ServiceCategoryFormAttachment.category_id, ServiceCategoryFormAttachment.form_id).where(
                ServiceCategoryFormAttachment.tenant_id == tenant_id,
                ServiceCategoryFormAttachment.category_id.in_(category_ids),
            )
        )
    ).all()
    for category_id, form_id in rows:
        result[category_id].append(form_id)
    return result


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slugify(value: str) -> str:
    base = _SLUG_RE.sub("-", value.lower()).strip("-")
    return base[:120] or "category"


def _slugify_service(value: str) -> str:
    base = _SLUG_RE.sub("-", value.lower()).strip("-")
    return base[:120] or "service"


async def _ensure_unique_category_slug(
    session: AsyncSession,
    tenant_id: str,
    desired: str | None,
    fallback_name: str,
    exclude_id: str | None = None,
) -> str:
    candidate = _slugify(desired) if (desired and desired.strip()) else _slugify(fallback_name)
    base = candidate
    suffix = 2
    while True:
        existing = await session.scalar(
            select(ServiceCategory.id).where(
                ServiceCategory.tenant_id == tenant_id,
                ServiceCategory.slug == candidate,
                ServiceCategory.id != (exclude_id or ""),
            )
        )
        if existing is None:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


async def _ensure_unique_service_slug(
    session: AsyncSession,
    tenant_id: str,
    desired: str | None,
    fallback_name: str,
    exclude_id: str | None = None,
) -> str:
    candidate = (
        _slugify_service(desired)
        if (desired and desired.strip())
        else _slugify_service(fallback_name)
    )
    base = candidate
    suffix = 2
    while True:
        existing = await session.scalar(
            select(Service.id).where(
                Service.tenant_id == tenant_id,
                Service.slug == candidate,
                Service.id != (exclude_id or ""),
            )
        )
        if existing is None:
            return candidate
        candidate = f"{base}-{suffix}"
        suffix += 1


async def list_tenant_service_categories(session: AsyncSession, tenant_slug: str):
    from app.schemas.catalog import ServiceCategoryListResponse

    tenant = await get_tenant_by_slug(session, tenant_slug)
    categories = (
        await session.scalars(
            select(ServiceCategory)
            .where(ServiceCategory.tenant_id == tenant.id)
            .order_by(ServiceCategory.sort_order.asc(), ServiceCategory.created_at.asc())
        )
    ).all()
    form_ids = await _category_form_ids(session, tenant.id, [c.id for c in categories])
    return ServiceCategoryListResponse(categories=[_category_to_summary(c, form_ids[c.id]) for c in categories])


async def list_public_service_categories(session: AsyncSession, tenant_slug: str):
    """Active categories in menu order, for the storefront's treatment filters. No staff-only data."""
    from app.schemas.catalog import ServiceCategoryListResponse

    tenant = await get_tenant_by_slug(session, tenant_slug)
    categories = (
        await session.scalars(
            select(ServiceCategory)
            .where(ServiceCategory.tenant_id == tenant.id, ServiceCategory.is_active.is_(True))
            .order_by(ServiceCategory.sort_order.asc(), ServiceCategory.created_at.asc())
        )
    ).all()
    return ServiceCategoryListResponse(categories=[_category_to_summary(c) for c in categories])


async def get_public_category_by_slug(
    session: AsyncSession, tenant_slug: str, category_slug: str
):
    from app.schemas.catalog import PublicCategoryResponse

    tenant = await get_tenant_by_slug(session, tenant_slug)
    normalized = category_slug.strip().lower()
    category = (
        await session.scalars(
            select(ServiceCategory).where(
                ServiceCategory.tenant_id == tenant.id,
                func.lower(ServiceCategory.slug) == normalized,
            )
        )
    ).one_or_none()
    if category is None:
        raise api_exception(
            status_code=404,
            code="service_category_not_found",
            message="Category not found.",
        )
    if not category.is_active:
        raise api_exception(
            status_code=404,
            code="service_category_not_active",
            message="Category is not currently available.",
        )
    services = (
        await session.scalars(
            select(Service)
            .options(selectinload(Service.location_links))
            .where(
                Service.tenant_id == tenant.id,
                Service.category_id == category.id,
                Service.is_active.is_(True),
            )
            .order_by(Service.sort_order.asc(), Service.created_at.asc())
        )
    ).all()
    return PublicCategoryResponse(
        category=_category_to_summary(category),
        services=[service_to_summary(service, tenant) for service in services],
    )


async def get_public_service_by_slug(
    session: AsyncSession, tenant_slug: str, service_slug: str
):
    from app.schemas.catalog import PublicServiceResponse

    tenant = await get_tenant_by_slug(session, tenant_slug)
    normalized = service_slug.strip().lower()
    service = (
        await session.scalars(
            select(Service)
            .options(selectinload(Service.location_links))
            .where(
                Service.tenant_id == tenant.id,
                func.lower(Service.slug) == normalized,
            )
        )
    ).one_or_none()
    if service is None:
        raise api_exception(
            status_code=404,
            code="service_not_found",
            message="Service not found.",
        )
    if not service.is_active:
        raise api_exception(
            status_code=404,
            code="service_not_active",
            message="Service is not currently available.",
        )
    category = None
    if service.category_id:
        category_row = await session.get(ServiceCategory, service.category_id)
        if category_row is not None and category_row.tenant_id == tenant.id:
            category = _category_to_summary(category_row)
    return PublicServiceResponse(
        service=service_to_summary(service, tenant),
        category=category,
    )


async def create_tenant_service_category(session: AsyncSession, tenant_slug: str, payload):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    name = payload.name.strip()
    existing = await session.scalar(
        select(ServiceCategory.id).where(
            ServiceCategory.tenant_id == tenant.id,
            func.lower(ServiceCategory.name) == name.lower(),
        )
    )
    if existing is not None:
        raise api_exception(
            status_code=409, code="conflict", message="A service category with that name already exists."
        )
    max_sort = (
        await session.scalar(
            select(func.max(ServiceCategory.sort_order)).where(ServiceCategory.tenant_id == tenant.id)
        )
    )
    slug = await _ensure_unique_category_slug(
        session, tenant.id, getattr(payload, "slug", None), name
    )
    category = ServiceCategory(
        tenant_id=tenant.id,
        name=name,
        sort_order=(int(max_sort) + 1) if max_sort is not None else 0,
        is_active=True,
        slug=slug,
    )
    session.add(category)
    await session.commit()
    await session.refresh(category)
    return _category_to_summary(category)


async def update_tenant_service_category(
    session: AsyncSession, tenant_slug: str, category_id: str, payload
):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    category = await _load_category_for_tenant(session, tenant.id, category_id)
    if payload.name is not None:
        new_name = payload.name.strip()
        if new_name.lower() != category.name.lower():
            duplicate = await session.scalar(
                select(ServiceCategory.id).where(
                    ServiceCategory.tenant_id == tenant.id,
                    func.lower(ServiceCategory.name) == new_name.lower(),
                    ServiceCategory.id != category.id,
                )
            )
            if duplicate is not None:
                raise api_exception(
                    status_code=409,
                    code="conflict",
                    message="A service category with that name already exists.",
                )
        category.name = new_name
    if payload.is_active is not None:
        category.is_active = payload.is_active
    if getattr(payload, "slug", None) is not None and payload.slug.strip():
        category.slug = await _ensure_unique_category_slug(
            session, tenant.id, payload.slug, category.name, exclude_id=category.id
        )
    elif getattr(payload, "clear_slug", False):
        category.slug = await _ensure_unique_category_slug(
            session, tenant.id, None, category.name, exclude_id=category.id
        )
    # Merchandising fields: set when provided, clear when corresponding flag set.
    for field, clear_flag in (
        ("outcome_headline", "clear_outcome_headline"),
        ("subheadline", "clear_subheadline"),
        ("guarantee_text", "clear_guarantee_text"),
        ("scarcity_hint", "clear_scarcity_hint"),
        ("featured_label", "clear_featured_label"),
        ("meta_description", "clear_meta_description"),
    ):
        value = getattr(payload, field, None)
        if value is not None:
            stripped = value.strip()
            setattr(category, field, stripped or None)
        elif getattr(payload, clear_flag, False):
            setattr(category, field, None)
    if getattr(payload, "clear_hero_image", False):
        category.hero_image_url = None
        category.hero_image_alt = None
    else:
        if payload.hero_image_url is not None:
            category.hero_image_url = payload.hero_image_url.strip() or None
        if payload.hero_image_alt is not None:
            category.hero_image_alt = payload.hero_image_alt.strip() or None
    if payload.value_stack is not None:
        category.value_stack = [item.model_dump(by_alias=False) for item in payload.value_stack] or None
    if payload.bonuses is not None:
        category.bonuses = [item.model_dump(by_alias=False) for item in payload.bonuses] or None
    if getattr(payload, "clear_social_proof", False):
        category.social_proof = None
    elif payload.social_proof is not None:
        category.social_proof = payload.social_proof.model_dump(by_alias=False)
    if payload.faqs is not None:
        category.faqs = [item.model_dump(by_alias=False) for item in payload.faqs] or None

    # Online booking rules inherited by the category's services.
    if payload.clear_booking_payment:
        category.booking_payment_mode = None
        category.booking_payment_value_cents = None
        category.booking_payment_percent = None
    elif payload.booking_payment_mode is not None:
        category.booking_payment_mode = payload.booking_payment_mode or None
        category.booking_payment_value_cents = (
            payload.booking_payment_value_cents if payload.booking_payment_mode == "partial_flat" else None
        )
        category.booking_payment_percent = (
            payload.booking_payment_percent if payload.booking_payment_mode == "partial_percent" else None
        )
    if payload.clear_is_taxable:
        category.is_taxable = None
    elif payload.is_taxable is not None:
        category.is_taxable = payload.is_taxable
    if payload.clear_require_card_on_file:
        category.require_card_on_file = None
    elif payload.require_card_on_file is not None:
        category.require_card_on_file = payload.require_card_on_file
    if payload.clear_provider_selection_mode:
        category.provider_selection_mode = None
    elif payload.provider_selection_mode:
        category.provider_selection_mode = payload.provider_selection_mode
    if payload.clear_financing:
        category.financing_mode = None
    elif payload.financing_mode is not None:
        category.financing_mode = payload.financing_mode
    await session.commit()
    await session.refresh(category)
    form_ids = await _category_form_ids(session, tenant.id, [category.id])
    return _category_to_summary(category, form_ids[category.id])


async def delete_tenant_service_category(
    session: AsyncSession, tenant_slug: str, category_id: str, move_to_category_id: str | None = None
) -> None:
    """Delete a category without deleting its services: they move to
    `move_to_category_id` (another category of this tenant) or become
    uncategorized, in the same transaction as the delete."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    category = await _load_category_for_tenant(session, tenant.id, category_id)
    target_id: str | None = None
    if move_to_category_id:
        if move_to_category_id == category.id:
            raise api_exception(422, "validation_error", "Choose a different category to move services into.")
        target = await _load_category_for_tenant(session, tenant.id, move_to_category_id)
        target_id = target.id
    # Move the services in SQL first: deleting the category through the ORM
    # would otherwise null the category of any service still in its collection.
    await session.execute(
        update(Service)
        .where(Service.tenant_id == tenant.id, Service.category_id == category.id)
        .values(category_id=target_id)
        .execution_options(synchronize_session="fetch")
    )
    await session.execute(
        delete(ServiceCategoryFormAttachment).where(ServiceCategoryFormAttachment.category_id == category.id)
    )
    await session.delete(category)
    await session.commit()


async def reorder_tenant_service_categories(session: AsyncSession, tenant_slug: str, payload):
    from app.schemas.catalog import ServiceCategoryListResponse

    tenant = await get_tenant_by_slug(session, tenant_slug)
    categories = (
        await session.scalars(
            select(ServiceCategory).where(ServiceCategory.tenant_id == tenant.id)
        )
    ).all()
    by_id = {c.id: c for c in categories}
    seen: set[str] = set()
    for index, category_id in enumerate(payload.ordered_ids):
        if category_id in seen:
            raise api_exception(
                status_code=422,
                code="duplicate_id",
                message=f"Duplicate category id in reorder payload: {category_id}",
            )
        seen.add(category_id)
        category = by_id.get(category_id)
        if category is None:
            raise api_exception(
                status_code=404,
                code="service_category_not_found",
                message=f"Category not found: {category_id}",
            )
        category.sort_order = index
    await session.commit()
    return await list_tenant_service_categories(session, tenant_slug)


async def reorder_tenant_services(session: AsyncSession, tenant_slug: str, payload):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    services = (
        await session.scalars(
            select(Service)
            .options(selectinload(Service.location_links))
            .where(Service.tenant_id == tenant.id)
        )
    ).all()
    by_id = {s.id: s for s in services}
    seen: set[str] = set()
    for index, service_id in enumerate(payload.ordered_ids):
        if service_id in seen:
            raise api_exception(
                status_code=422,
                code="duplicate_id",
                message=f"Duplicate service id in reorder payload: {service_id}",
            )
        seen.add(service_id)
        service = by_id.get(service_id)
        if service is None:
            raise api_exception(
                status_code=404,
                code="service_not_found",
                message=f"Service not found: {service_id}",
            )
        service.sort_order = index
    await session.commit()
    return await list_tenant_services(session, tenant_slug)


async def update_tenant_service(
    session: AsyncSession, tenant_slug: str, service_id: str, payload
):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)

    if payload.name is not None:
        new_name = payload.name.strip()
        if new_name.lower() != service.name.lower():
            existing_id = await session.scalar(
                select(Service.id).where(
                    Service.tenant_id == tenant.id,
                    func.lower(Service.name) == new_name.lower(),
                    Service.id != service.id,
                )
            )
            if existing_id is not None:
                raise api_exception(
                    status_code=409,
                    code="conflict",
                    message="A service with this name already exists for the tenant.",
                )
        service.name = new_name
    if payload.clear_description:
        service.description = None
    elif payload.description is not None:
        cleaned = payload.description.strip()
        service.description = cleaned if cleaned else None
    if payload.duration_minutes is not None:
        service.duration_minutes = payload.duration_minutes
    if payload.setup_buffer_minutes is not None:
        service.setup_buffer_minutes = payload.setup_buffer_minutes
    if payload.cleanup_buffer_minutes is not None:
        service.cleanup_buffer_minutes = payload.cleanup_buffer_minutes
    if payload.price_cents is not None:
        service.price_cents = payload.price_cents
    if payload.deposit_cents is not None:
        service.deposit_cents = payload.deposit_cents
    if service.deposit_cents > service.price_cents:
        raise api_exception(
            status_code=422,
            code="invalid_deposit",
            message="Deposit cannot exceed the service price.",
        )
    if payload.is_active is not None:
        service.is_active = payload.is_active
    if payload.clear_category:
        service.category_id = None
        service.category = None
    elif payload.category_id is not None:
        category = await _load_category_for_tenant(session, tenant.id, payload.category_id)
        service.category_id = category.id
        service.category = category

    if payload.location_ids is not None:
        requested = list(dict.fromkeys(payload.location_ids))
        if requested:
            located = (
                await session.scalars(
                    select(Location).where(
                        Location.tenant_id == tenant.id,
                        Location.id.in_(requested),
                    )
                )
            ).all()
            found = {loc.id for loc in located}
            missing = [lid for lid in requested if lid not in found]
            if missing:
                raise api_exception(
                    status_code=404,
                    code="not_found",
                    message="One or more locations were not found for this tenant.",
                )
        for link in list(service.location_links):
            await session.delete(link)
        await session.flush()
        service.location_links = [
            ServiceLocation(tenant_id=tenant.id, location_id=lid) for lid in requested
        ]

    # Financing link: follow the studio, hide it for this service, or use the service's own link.
    if getattr(payload, "inherit_financing", False):
        service.financing_mode = None
        service.financing_url = None
    elif getattr(payload, "financing_mode", None) is not None:
        service.financing_mode = payload.financing_mode
        service.financing_url = payload.financing_url.strip() if payload.financing_mode == "custom" else None

    # Phase J: merchandising fields
    if getattr(payload, "slug", None) is not None and payload.slug.strip():
        service.slug = await _ensure_unique_service_slug(
            session, tenant.id, payload.slug, service.name, exclude_id=service.id
        )
    elif getattr(payload, "clear_slug", False):
        service.slug = await _ensure_unique_service_slug(
            session, tenant.id, None, service.name, exclude_id=service.id
        )
    for field, clear_flag in (
        ("outcome_headline", "clear_outcome_headline"),
        ("subheadline", "clear_subheadline"),
        ("guarantee_text", "clear_guarantee_text"),
        ("scarcity_hint", "clear_scarcity_hint"),
        ("featured_label", "clear_featured_label"),
        ("meta_description", "clear_meta_description"),
    ):
        value = getattr(payload, field, None)
        if value is not None:
            stripped = value.strip()
            setattr(service, field, stripped or None)
        elif getattr(payload, clear_flag, False):
            setattr(service, field, None)
    if getattr(payload, "cost_cents", None) is not None:
        service.cost_cents = payload.cost_cents
    elif getattr(payload, "clear_cost", False):
        service.cost_cents = None
    if getattr(payload, "compare_at_price_cents", None) is not None:
        # The schema can only compare against a price sent in the same request; check the saved one too.
        if payload.compare_at_price_cents <= service.price_cents:
            raise api_exception(
                422, "validation_error", "compareAtPriceCents must be greater than the service price to act as an anchor."
            )
        service.compare_at_price_cents = payload.compare_at_price_cents
    elif getattr(payload, "clear_compare_at_price", False):
        service.compare_at_price_cents = None
    if getattr(payload, "clear_image", False):
        service.image_url = None
        service.image_alt_text = None
    else:
        if getattr(payload, "image_url", None) is not None:
            value = payload.image_url.strip()
            service.image_url = value or None
        if getattr(payload, "image_alt_text", None) is not None:
            value = payload.image_alt_text.strip()
            service.image_alt_text = value or None
    if getattr(payload, "clear_before_image", False):
        service.before_image_url = None
        service.before_image_alt = None
    else:
        if getattr(payload, "before_image_url", None) is not None:
            value = payload.before_image_url.strip()
            service.before_image_url = value or None
        if getattr(payload, "before_image_alt", None) is not None:
            value = payload.before_image_alt.strip()
            service.before_image_alt = value or None
    if getattr(payload, "clear_after_image", False):
        service.after_image_url = None
        service.after_image_alt = None
    else:
        if getattr(payload, "after_image_url", None) is not None:
            value = payload.after_image_url.strip()
            service.after_image_url = value or None
        if getattr(payload, "after_image_alt", None) is not None:
            value = payload.after_image_alt.strip()
            service.after_image_alt = value or None
    if getattr(payload, "value_stack", None) is not None:
        service.value_stack = [
            item.model_dump(by_alias=False) for item in payload.value_stack
        ]
    if getattr(payload, "bonuses", None) is not None:
        service.bonuses = [
            item.model_dump(by_alias=False) for item in payload.bonuses
        ]
    if getattr(payload, "clear_social_proof", False):
        service.social_proof = None
    elif getattr(payload, "social_proof", None) is not None:
        service.social_proof = payload.social_proof.model_dump(by_alias=False)

    # Online booking fields
    if getattr(payload, "clear_online_booking_description", False):
        service.online_booking_description = None
    elif getattr(payload, "online_booking_description", None) is not None:
        cleaned = payload.online_booking_description.strip()
        service.online_booking_description = cleaned or None
    if getattr(payload, "inherit_is_taxable", False):
        service.is_taxable = None
    elif getattr(payload, "is_taxable", None) is not None:
        service.is_taxable = payload.is_taxable
    if getattr(payload, "inherit_require_card_on_file", False):
        service.require_card_on_file = None
    elif getattr(payload, "require_card_on_file", None) is not None:
        service.require_card_on_file = payload.require_card_on_file
    if getattr(payload, "inherit_booking_payment", False):
        service.booking_payment_mode = None
        service.booking_payment_value_cents = None
        service.booking_payment_percent = None
    else:
        if getattr(payload, "booking_payment_mode", None) is not None:
            service.booking_payment_mode = payload.booking_payment_mode or None
        if getattr(payload, "booking_payment_value_cents", None) is not None:
            service.booking_payment_value_cents = payload.booking_payment_value_cents
        elif getattr(payload, "clear_booking_payment_value", False):
            service.booking_payment_value_cents = None
        if getattr(payload, "booking_payment_percent", None) is not None:
            service.booking_payment_percent = payload.booking_payment_percent
        if service.booking_payment_mode == "partial_flat" and service.booking_payment_value_cents is None:
            raise api_exception(422, "validation_error", "Enter the fixed amount to collect when booking.")
    if getattr(payload, "provider_selection_mode", None) is not None:
        service.provider_selection_mode = payload.provider_selection_mode or None

    await session.commit()
    service = await _load_service_for_tenant(session, tenant.id, service.id)
    return service_to_summary(service, tenant)


async def duplicate_tenant_service(session: AsyncSession, tenant_slug: str, service_id: str):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    source = await _load_service_for_tenant(session, tenant.id, service_id)

    base = f"{source.name} (Copy)"
    candidate = base
    suffix = 2
    while True:
        existing = await session.scalar(
            select(Service.id).where(
                Service.tenant_id == tenant.id,
                func.lower(Service.name) == candidate.lower(),
            )
        )
        if existing is None:
            break
        candidate = f"{base} {suffix}"
        suffix += 1

    max_sort = await session.scalar(
        select(func.max(Service.sort_order)).where(Service.tenant_id == tenant.id)
    )
    duplicate = Service(
        tenant_id=tenant.id,
        name=candidate,
        description=source.description,
        duration_minutes=source.duration_minutes,
        setup_buffer_minutes=source.setup_buffer_minutes,
        cleanup_buffer_minutes=source.cleanup_buffer_minutes,
        price_cents=source.price_cents,
        deposit_cents=source.deposit_cents,
        is_active=source.is_active,
        category_id=source.category_id,
        # Keep the source's own online booking and tax rules; unset ones keep following the category.
        is_taxable=source.is_taxable,
        require_card_on_file=source.require_card_on_file,
        booking_payment_mode=source.booking_payment_mode,
        booking_payment_value_cents=source.booking_payment_value_cents,
        booking_payment_percent=source.booking_payment_percent,
        provider_selection_mode=source.provider_selection_mode,
        financing_mode=source.financing_mode,
        financing_url=source.financing_url,
        sort_order=(int(max_sort) + 1) if max_sort is not None else 0,
    )
    duplicate.location_links = [
        ServiceLocation(tenant_id=tenant.id, location_id=link.location_id)
        for link in source.location_links
    ]
    session.add(duplicate)
    await session.commit()
    duplicate = await _load_service_for_tenant(session, tenant.id, duplicate.id)
    return service_to_summary(duplicate, tenant)


async def delete_tenant_service(
    session: AsyncSession, tenant_slug: str, service_id: str
) -> None:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)

    # A service that is referenced by bookings or drafts cannot be deleted
    # without destroying historical truth. Block deletion and instruct the
    # operator to deactivate instead.
    booking_count = await session.scalar(
        select(func.count(Booking.id)).where(Booking.service_id == service.id)
    )
    draft_count = await session.scalar(
        select(func.count(BookingDraft.id)).where(BookingDraft.service_id == service.id)
    )
    if (booking_count or 0) > 0 or (draft_count or 0) > 0:
        raise api_exception(
            status_code=409,
            code="service_in_use",
            message="This service is used by existing bookings or drafts and cannot be deleted. Deactivate it instead.",
        )

    # Detach dependent links before deleting the service.
    await session.execute(
        delete(ServiceLocation).where(ServiceLocation.service_id == service.id)
    )
    await session.execute(
        delete(ProviderService).where(ProviderService.service_id == service.id)
    )
    await session.execute(
        delete(ServiceResource).where(ServiceResource.service_id == service.id)
    )
    await session.execute(
        delete(ServiceFormAttachment).where(ServiceFormAttachment.service_id == service.id)
    )
    await session.execute(
        delete(FormServiceExclusion).where(FormServiceExclusion.service_id == service.id)
    )
    await session.delete(service)
    await session.commit()


async def list_tenant_service_provider_variants(
    session: AsyncSession, tenant_slug: str, service_id: str
):
    from app.schemas.catalog import (
        ProviderServiceVariantEntry,
        ProviderServiceVariantListResponse,
    )

    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)
    rows = (
        await session.scalars(
            select(ProviderService)
            .where(ProviderService.service_id == service.id, ProviderService.tenant_id == tenant.id)
            .order_by(ProviderService.created_at.asc())
        )
    ).all()
    return ProviderServiceVariantListResponse(
        service_id=service.id,
        variants=[
            ProviderServiceVariantEntry(
                provider_id=row.provider_id,
                price_cents=row.price_cents_override,
                duration_minutes=row.duration_minutes_override,
                deposit_cents=row.deposit_cents_override,
                commission_flat_cents=row.commission_flat_cents,
                commission_basis_points=row.commission_basis_points,
            )
            for row in rows
        ],
    )


async def replace_tenant_service_provider_variants(
    session: AsyncSession, tenant_slug: str, service_id: str, payload
):
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)

    # Build by provider for upsert
    rows = (
        await session.scalars(
            select(ProviderService).where(
                ProviderService.service_id == service.id, ProviderService.tenant_id == tenant.id
            )
        )
    ).all()
    by_provider = {row.provider_id: row for row in rows}

    seen: set[str] = set()
    for entry in payload.variants:
        if entry.provider_id in seen:
            raise api_exception(
                status_code=422,
                code="duplicate_provider",
                message=f"Duplicate provider in variants: {entry.provider_id}",
            )
        seen.add(entry.provider_id)

        row = by_provider.get(entry.provider_id)
        if row is None:
            # Verify provider belongs to tenant and is linked to service.
            provider = (
                await session.scalars(
                    select(Provider).where(
                        Provider.id == entry.provider_id, Provider.tenant_id == tenant.id
                    )
                )
            ).one_or_none()
            if provider is None:
                raise api_exception(
                    status_code=404,
                    code="provider_not_found",
                    message=f"Provider not found: {entry.provider_id}",
                )
            row = ProviderService(
                tenant_id=tenant.id,
                provider_id=entry.provider_id,
                service_id=service.id,
            )
            session.add(row)

        if entry.deposit_cents is not None:
            base_price = entry.price_cents if entry.price_cents is not None else service.price_cents
            if entry.deposit_cents > base_price:
                raise api_exception(
                    status_code=422,
                    code="invalid_deposit",
                    message="Variant deposit cannot exceed the effective price.",
                )
        if entry.commission_flat_cents is not None and entry.commission_basis_points is not None:
            raise api_exception(
                status_code=422,
                code="invalid_commission",
                message="Provide either a flat commission or a percent commission, not both.",
            )
        row.price_cents_override = entry.price_cents
        row.duration_minutes_override = entry.duration_minutes
        row.deposit_cents_override = entry.deposit_cents
        row.commission_flat_cents = entry.commission_flat_cents
        row.commission_basis_points = entry.commission_basis_points

    # For provider variants not in payload, clear overrides (preserve link).
    for provider_id, row in by_provider.items():
        if provider_id not in seen:
            row.price_cents_override = None
            row.duration_minutes_override = None
            row.deposit_cents_override = None
            row.commission_flat_cents = None
            row.commission_basis_points = None

    await session.commit()
    return await list_tenant_service_provider_variants(session, tenant_slug, service_id)


async def list_tenant_provider_service_variants(
    session: AsyncSession, tenant_slug: str, provider_id: str
):
    """List all services for a provider with their variant overrides."""
    from app.schemas.catalog import (
        ProviderServiceVariantEntry,
        ProviderServiceVariantListResponse,
    )

    tenant = await get_tenant_by_slug(session, tenant_slug)
    provider = (
        await session.scalars(
            select(Provider).where(
                Provider.id == provider_id, Provider.tenant_id == tenant.id
            )
        )
    ).one_or_none()
    if provider is None:
        raise api_exception(404, "not_found", "Provider not found.")

    rows = (
        await session.scalars(
            select(ProviderService)
            .where(ProviderService.provider_id == provider.id, ProviderService.tenant_id == tenant.id)
            .order_by(ProviderService.created_at.asc())
        )
    ).all()

    # Build a map of service_id -> variant entry
    variant_map: dict[str, ProviderServiceVariantEntry] = {}
    for row in rows:
        variant_map[row.service_id] = ProviderServiceVariantEntry(
            provider_id=row.provider_id,
            price_cents=row.price_cents_override,
            duration_minutes=row.duration_minutes_override,
            deposit_cents=row.deposit_cents_override,
            commission_flat_cents=row.commission_flat_cents,
            commission_basis_points=row.commission_basis_points,
        )

    # Get all services for this provider
    services = (
        await session.scalars(
            select(Service)
            .where(Service.tenant_id == tenant.id, Service.id.in_(provider.service_ids))
            .order_by(Service.name.asc())
        )
    ).all()

    return ProviderServiceVariantListResponse(
        service_id="",  # not applicable for provider-centric view
        variants=[
            variant_map.get(svc.id, ProviderServiceVariantEntry(
                provider_id=provider.id,
                price_cents=None,
                duration_minutes=None,
                deposit_cents=None,
                commission_flat_cents=None,
                commission_basis_points=None,
            ))
            for svc in services
        ],
    )


async def list_service_resources(
    session: AsyncSession, tenant_slug: str, service_id: str
):
    from app.schemas.catalog import ServiceResourceEntry, ServiceResourceListResponse
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)
    rows = (
        await session.scalars(
            select(ServiceResource)
            .where(ServiceResource.service_id == service.id, ServiceResource.tenant_id == tenant.id)
        )
    ).all()
    return ServiceResourceListResponse(
        service_id=service.id,
        resources=[ServiceResourceEntry(resource_id=r.resource_id, quantity=r.quantity) for r in rows],
    )


async def replace_service_resources(
    session: AsyncSession, tenant_slug: str, service_id: str, payload
):
    from app.schemas.catalog import ServiceResourceEntry, ServiceResourceListResponse
    tenant = await get_tenant_by_slug(session, tenant_slug)
    service = await _load_service_for_tenant(session, tenant.id, service_id)

    # Delete existing links
    existing = (
        await session.scalars(
            select(ServiceResource).where(
                ServiceResource.service_id == service.id, ServiceResource.tenant_id == tenant.id
            )
        )
    ).all()
    for row in existing:
        await session.delete(row)
    await session.flush()

    # Insert new links
    for entry in payload.resources:
        # Verify resource belongs to tenant
        resource = await session.scalar(
            select(Resource).where(Resource.id == entry.resource_id, Resource.tenant_id == tenant.id)
        )
        if resource is None:
            raise api_exception(404, "not_found", f"Resource not found: {entry.resource_id}")
        if resource.kind != "room" and entry.quantity > (resource.quantity or 1):
            raise api_exception(
                422,
                "validation_error",
                f"{resource.name} has {resource.quantity} unit(s); a booking can't use {entry.quantity}.",
            )
        session.add(ServiceResource(
            tenant_id=tenant.id,
            service_id=service.id,
            resource_id=entry.resource_id,
            quantity=entry.quantity,
        ))

    await session.commit()
    return await list_service_resources(session, tenant_slug, service_id)
