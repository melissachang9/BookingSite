from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.http import api_exception
from app.core.security import decode_token
from app.db.models import (
    Booking,
    BookingDraft,
    BookingDraftAddOn,
    BookingDraftFormRequirement,
    BookingItem,
    BookingDraftIntakePlan,
    BookingPaymentEvent,
    Customer,
    FormDefinition,
    FormVersion,
    Location,
    Payment,
    PaymentEvent,
    Provider,
    ResourceAllocation,
    Service,
    FormServiceExclusion,
    ServiceCategoryFormAttachment,
    ServiceFormAttachment,
    ServiceLocation,
    SlotHold,
    Tenant,
    User,
)
from app.schemas.bookings import BookingListResponse, BookingSummaryResponse, CancelManageBookingRequest, CustomerManageBookingResponse, RescheduleManageBookingRequest
from app.services.payment_processor import refund_payment_via_processor
from app.services.audit import record_audit
from app.services.ad_conversions import queue_conversion_events
from app.services.funnel import track as track_funnel
from app.services.auth import assert_tenant_permission
from app.services.state_machine import ACTIVE_BOOKING_DRAFT_STATUSES, guard_transition
from app.services.wallet import record_wallet_transaction
from app.schemas.booking_drafts import (
    BookingDraftSummaryResponse,
    CreateBookingDraftRequest,
    ReleaseBookingDraftRequest,
    UpdateBookingDraftRequest,
)
from app.services.availability import list_availability
from app.services.presenters import booking_draft_to_summary, booking_to_summary, tenant_to_summary
from app.services.resource_availability import reserve_resources
from app.services.service_add_ons import resolve_add_ons
from app.services.service_terms import provider_service_link, resolve_booking_deposit, resolve_service_terms
from app.services.tenants import get_tenant_by_slug
from app.services.timezones import resolve_zone


ACTIVE_DRAFT_STATUSES = ACTIVE_BOOKING_DRAFT_STATUSES


async def _location_date_text(
    session: AsyncSession, location_id: str | None, tenant: Tenant, instant: datetime
) -> str:
    """Date of ``instant`` in the location's timezone (business tz fallback)."""
    location_tz: str | None = None
    if location_id:
        location_tz = await session.scalar(
            select(Location.time_zone).where(Location.id == location_id)
        )
    return instant.astimezone(resolve_zone(location_tz, tenant.timezone)).date().isoformat()
MANAGE_LINK_ERROR_MESSAGE = "Manage booking link is invalid or expired."


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _ensure_not_expired(draft: BookingDraft) -> None:
    """Reject work on a draft whose hold has lapsed or was released.

    Confirmed drafts pass (callers handle them via confirmed_booking_id).
    """
    if draft.status == "expired":
        raise api_exception(409, "conflict", "Booking draft has expired.")
    if draft.status == "canceled":
        raise api_exception(409, "conflict", "This hold was released by the business.")
    if draft.status not in ACTIVE_DRAFT_STATUSES:
        return
    if _ensure_aware(draft.expires_at) <= datetime.now(timezone.utc):
        raise api_exception(409, "conflict", "Booking draft has expired.")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _apply_sms_consent(customer: Customer, consent: object, phone: str | None) -> None:
    """Record the client's own choice on the booking page; reminders text the number they gave."""
    if consent is None:
        return
    customer.sms_consent = bool(consent)
    if consent and phone:
        customer.sms_phone = phone


_ATTRIBUTION_FIELDS = (
    ("utm_source", 64),
    ("utm_medium", 64),
    ("utm_campaign", 128),
    ("referrer_url", 500),
    ("landing_path", 255),
    # Ad-platform click IDs (Google Ads gclid, Meta fbclid): what lets a booking be matched back to an ad.
    ("gclid", 128),
    ("fbclid", 128),
)


def _attribution_columns(attribution: object | None) -> dict[str, str | None]:
    """Cleaned attribution for a new draft. Source and medium are lowercased so "Instagram" and
    "instagram" group together in reports; empty values become null."""
    columns: dict[str, str | None] = {name: None for name, _ in _ATTRIBUTION_FIELDS}
    if attribution is None:
        return columns
    values = {
        "utm_source": getattr(attribution, "source", None),
        "utm_medium": getattr(attribution, "medium", None),
        "utm_campaign": getattr(attribution, "campaign", None),
        "referrer_url": getattr(attribution, "referrer_url", None),
        "landing_path": getattr(attribution, "landing_path", None),
        "gclid": getattr(attribution, "gclid", None),
        "fbclid": getattr(attribution, "fbclid", None),
    }
    for name, limit in _ATTRIBUTION_FIELDS:
        value = (values[name] or "").strip()[:limit]
        if value and name in ("utm_source", "utm_medium"):
            value = value.lower()
        columns[name] = value or None
    return columns


async def _upsert_customer(
    session: AsyncSession,
    tenant_id: str,
    payload: dict[str, str | None],
    assign_owner_user_id: str | None = None,
    source_channel: str = "public_online",
    first_touch: dict[str, str | None] | None = None,
) -> Customer:
    email = payload.get("email")
    phone = payload.get("phone")
    referred_by = payload.get("referred_by")
    sms_consent = payload.get("sms_consent")
    query = select(Customer).where(Customer.tenant_id == tenant_id)
    if email:
        query = query.where(Customer.email == email)
    elif phone:
        query = query.where(Customer.phone == phone)
    else:
        query = query.where(Customer.id == "")
    customer = await session.scalar(query)
    now = datetime.now(timezone.utc)
    if customer is None:
        customer = Customer(
            tenant_id=tenant_id,
            name=payload["name"] or "Guest",
            email=email,
            phone=phone,
            referred_by=referred_by or None,
            owner_user_id=assign_owner_user_id,
            acquired_at=now,
            source_channel=source_channel,
        )
        # Only a brand-new customer gets a first touch; returning customers keep the one they have.
        if first_touch:
            customer.first_touch_source = first_touch.get("utm_source")
            customer.first_touch_medium = first_touch.get("utm_medium")
            customer.first_touch_campaign = first_touch.get("utm_campaign")
            customer.first_touch_referrer_url = first_touch.get("referrer_url")
            customer.first_touch_landing_path = first_touch.get("landing_path")
            customer.first_touch_gclid = first_touch.get("gclid")
            customer.first_touch_fbclid = first_touch.get("fbclid")
        _apply_sms_consent(customer, sms_consent, phone)
        session.add(customer)
        await session.flush()
        return customer

    customer.name = payload["name"] or customer.name
    customer.email = email or customer.email
    customer.phone = phone or customer.phone
    _apply_sms_consent(customer, sms_consent, phone)
    if customer.acquired_at is None:
        customer.acquired_at = now
        customer.source_channel = source_channel
    await session.flush()
    return customer


def _reminder_hours_for_tenant(tenant: Tenant) -> int:
    raw_hours = tenant.settings_json.get("reminderHoursBefore", 24)
    return raw_hours if isinstance(raw_hours, int) and raw_hours >= 1 else 24


async def _upsert_intake_plan(
    session: AsyncSession,
    tenant: Tenant,
    draft: BookingDraft,
    completion_timing: str,
) -> BookingDraftIntakePlan:
    reminder_hours = _reminder_hours_for_tenant(tenant)
    starts_at = _ensure_aware(draft.starts_at)
    now = datetime.now(timezone.utc)
    plan = draft.intake_plan
    if plan is None:
        plan = BookingDraftIntakePlan(
            tenant_id=draft.tenant_id,
            booking_draft_id=draft.id,
            completion_timing=completion_timing,
            status="pending",
        )
        session.add(plan)
        draft.intake_plan = plan

    plan.completion_timing = completion_timing
    if completion_timing == "before_visit":
        reminder_at = max(now, starts_at - timedelta(hours=reminder_hours))
        plan.status = "reminders_scheduled"
        plan.due_at = starts_at
        plan.email_reminder_scheduled_at = reminder_at
        plan.sms_reminder_scheduled_at = reminder_at
    else:
        plan.status = "required_before_booking"
        plan.due_at = _ensure_aware(draft.expires_at)
        plan.email_reminder_scheduled_at = None
        plan.sms_reminder_scheduled_at = None

    await session.flush()
    return plan


async def load_category_forms(
    session: AsyncSession, tenant_id: str, service_id: str
) -> list[tuple[FormDefinition, FormVersion]]:
    """Active forms the service's category requires, each with its latest version."""
    category_id = await session.scalar(
        select(Service.category_id).where(Service.id == service_id, Service.tenant_id == tenant_id)
    )
    if category_id is None:
        return []
    forms = (
        await session.scalars(
            select(FormDefinition)
            .options(selectinload(FormDefinition.versions))
            .join(ServiceCategoryFormAttachment, ServiceCategoryFormAttachment.form_id == FormDefinition.id)
            .where(
                ServiceCategoryFormAttachment.tenant_id == tenant_id,
                ServiceCategoryFormAttachment.category_id == category_id,
                FormDefinition.tenant_id == tenant_id,
                FormDefinition.is_active == True,
            )
        )
    ).all()
    resolved: list[tuple[FormDefinition, FormVersion]] = []
    for form_def in forms:
        latest = max(form_def.versions, key=lambda version: version.version_number, default=None)
        if latest is not None:
            resolved.append((form_def, latest))
    return resolved


async def _attach_form_requirements(session: AsyncSession, draft: BookingDraft) -> None:
    """Attach all form requirements for the service to the booking draft."""
    # Forms explicitly attached to this service
    attachments = (
        await session.scalars(
            select(ServiceFormAttachment)
            .options(selectinload(ServiceFormAttachment.form), selectinload(ServiceFormAttachment.form_version))
            .where(
                ServiceFormAttachment.tenant_id == draft.tenant_id,
                ServiceFormAttachment.service_id == draft.service_id,
            )
        )
    ).all()

    # Forms that apply to all services
    all_service_forms = (
        await session.scalars(
            select(FormDefinition)
            .options(selectinload(FormDefinition.versions))
            .where(
                FormDefinition.tenant_id == draft.tenant_id,
                FormDefinition.applies_to_all_services == True,
                FormDefinition.is_active == True,
            )
        )
    ).all()

    category_forms = await load_category_forms(session, draft.tenant_id, draft.service_id)

    if not attachments and not all_service_forms and not category_forms:
        return

    seen_form_ids: set[str] = set()
    # Only customer forms due before booking block the draft; pre-visit,
    # post-visit and internal forms are collected later.
    needs_pre_booking_form = False

    for attachment in attachments:
        scope = attachment.form.scope if attachment.form is not None else "customer"
        if scope != "customer":
            # Internal forms are filled in by staff from the client's profile, never requested from the client.
            continue
        if scope == "customer" and (attachment.customer_prompt_timing or "pre_booking") == "pre_booking":
            needs_pre_booking_form = True
        session.add(
            BookingDraftFormRequirement(
                tenant_id=draft.tenant_id,
                booking_draft_id=draft.id,
                form_id=attachment.form_id,
                form_version_id=attachment.form_version_id,
                scope=scope,
                customer_prompt_timing=attachment.customer_prompt_timing,
                status="pending",
            )
        )
        seen_form_ids.add(attachment.form_id)

    # Forms for every service, then forms the service's category requires. Each form once.
    pending_forms: list[tuple[FormDefinition, FormVersion | None]] = [(form_def, None) for form_def in all_service_forms]
    pending_forms.extend((form_def, version) for form_def, version in category_forms)
    # A service can opt out of forms that "all services" or its category would otherwise require.
    opted_out = set(
        (
            await session.scalars(
                select(FormServiceExclusion.form_id).where(
                    FormServiceExclusion.tenant_id == draft.tenant_id,
                    FormServiceExclusion.service_id == draft.service_id,
                )
            )
        ).all()
    )
    for form_def, latest_version in pending_forms:
        if form_def.id in seen_form_ids or form_def.id in opted_out:
            continue
        seen_form_ids.add(form_def.id)
        if form_def.scope != "customer":
            continue
        if latest_version is None:
            latest_version = next(
                (v for v in sorted(form_def.versions, key=lambda v: v.version_number, reverse=True)),
                None,
            )
        if latest_version is None:
            continue
        if form_def.scope == "customer" and (form_def.customer_prompt_timing or "pre_booking") == "pre_booking":
            needs_pre_booking_form = True
        session.add(
            BookingDraftFormRequirement(
                tenant_id=draft.tenant_id,
                booking_draft_id=draft.id,
                form_id=form_def.id,
                form_version_id=latest_version.id,
                scope=form_def.scope,
                customer_prompt_timing=form_def.customer_prompt_timing or "pre_booking",
                status="pending",
            )
        )

    if needs_pre_booking_form:
        guard_transition("booking_draft", draft.id, draft.status, "awaiting_form")
        draft.status = "awaiting_form"
    await session.flush()


def _is_pending_pre_booking_requirement(requirement: BookingDraftFormRequirement) -> bool:
    return (
        requirement.scope == "customer"
        and (requirement.customer_prompt_timing or "pre_booking") == "pre_booking"
        and requirement.status == "pending"
    )


def _has_pending_pre_booking_requirements(draft: BookingDraft) -> bool:
    return any(_is_pending_pre_booking_requirement(requirement) for requirement in draft.form_requirements)


async def _load_booking_draft(
    session: AsyncSession,
    booking_draft_id: str,
    tenant_id: str | None = None,
    *,
    for_update: bool = False,
) -> BookingDraft:
    filters = [BookingDraft.id == booking_draft_id]
    if tenant_id is not None:
        filters.append(BookingDraft.tenant_id == tenant_id)

    query = select(BookingDraft)
    if for_update:
        # Serialize promotion paths (payment completion, staff confirm, release)
        # so a draft can't be confirmed twice or confirmed while being released.
        # A locking read must show the row as it is NOW, not as this session
        # last saw it (a hold may have been released or expired meanwhile).
        query = query.with_for_update(of=BookingDraft).execution_options(populate_existing=True)
    draft = await session.scalar(
        query
        .options(
            selectinload(BookingDraft.tenant),
            selectinload(BookingDraft.service).selectinload(Service.location_links),
            selectinload(BookingDraft.provider).selectinload(Provider.location_links),
            selectinload(BookingDraft.provider).selectinload(Provider.service_links),
            selectinload(BookingDraft.customer),
            selectinload(BookingDraft.hold),
            selectinload(BookingDraft.intake_plan),
            selectinload(BookingDraft.form_requirements).selectinload(BookingDraftFormRequirement.form_version),
            selectinload(BookingDraft.add_ons),
        )
        .where(*filters)
    )
    if draft is None:
        raise api_exception(404, "not_found", "Booking draft was not found.")
    return draft


async def _load_booking(
    session: AsyncSession,
    booking_id: str,
    tenant_id: str | None = None,
) -> Booking:
    filters = [Booking.id == booking_id]
    if tenant_id is not None:
        filters.append(Booking.tenant_id == tenant_id)

    booking = await session.scalar(
        select(Booking)
        .options(
            selectinload(Booking.tenant),
            selectinload(Booking.service).selectinload(Service.location_links).selectinload(ServiceLocation.location),
            selectinload(Booking.service).selectinload(Service.form_attachments),
            selectinload(Booking.provider).selectinload(Provider.location_links),
            selectinload(Booking.provider).selectinload(Provider.service_links),
            selectinload(Booking.customer),
            selectinload(Booking.payments).selectinload(Payment.events),
            selectinload(Booking.payment_events),
            selectinload(Booking.items),
            selectinload(Booking.source_draft).selectinload(BookingDraft.intake_plan),
        )
        .where(*filters)
    )
    if booking is None:
        raise api_exception(404, "not_found", "Booking was not found.")
    return booking


def _booking_source_channel(draft: BookingDraft) -> str:
    """Channel a booking came through, for reporting: staff_entered, referral, or online."""
    if draft.booking_method == "staff_entered":
        return "staff_entered"
    if draft.customer is not None and draft.customer.referred_by:
        return "referral"
    return "online"


async def _promote_draft_to_booking(
    session: AsyncSession,
    draft: BookingDraft,
    *,
    deposit_status: str,
    payment_resolution: str,
    event_kind: str,
    event_amount_cents: int,
    event_payload: dict[str, str | int | None],
) -> Booking:
    booking = Booking(
        tenant_id=draft.tenant_id,
        customer_id=draft.customer_id or "",
        service_id=draft.service_id,
        provider_id=draft.provider_id,
        location_id=draft.location_id,
        status="confirmed",
        booking_method=draft.booking_method,
        deposit_status=deposit_status,
        payment_resolution=payment_resolution,
        starts_at=draft.starts_at,
        ends_at=draft.ends_at,
        price_cents=draft.price_cents,
        deposit_cents=draft.deposit_cents,
        source_channel=_booking_source_channel(draft),
        notes=draft.notes,
        ad_consent=draft.ad_consent,
        **{name: getattr(draft, name) for name, _ in _ATTRIBUTION_FIELDS},
    )
    session.add(booking)
    await session.flush()
    await queue_conversion_events(session, booking)
    track_funnel(session, draft, "booking_confirmed", booking_id=booking.id)
    # A customer's first booking is recorded once, so "time to first booking" and cohorts stay stable.
    if draft.customer is not None and draft.customer.first_booking_at is None:
        draft.customer.first_booking_id = booking.id
        draft.customer.first_booking_at = booking.created_at or datetime.now(timezone.utc)

    # Chosen add-ons become line items, so totals, tax and balance include them.
    draft_add_ons = (
        await session.scalars(
            select(BookingDraftAddOn).where(
                BookingDraftAddOn.tenant_id == draft.tenant_id,
                BookingDraftAddOn.booking_draft_id == draft.id,
            )
        )
    ).all()
    for add_on in draft_add_ons:
        session.add(
            BookingItem(
                tenant_id=draft.tenant_id,
                booking_id=booking.id,
                source_add_on_id=add_on.add_on_id,
                name=add_on.name,
                price_cents=add_on.price_cents,
                quantity=1,
            )
        )

    # The draft's room/equipment reservation now belongs to the booking.
    await session.execute(
        update(ResourceAllocation)
        .where(
            ResourceAllocation.tenant_id == draft.tenant_id,
            ResourceAllocation.booking_draft_id == draft.id,
        )
        .values(booking_id=booking.id)
    )

    session.add(
        BookingPaymentEvent(
            tenant_id=draft.tenant_id,
            booking_id=booking.id,
            event_kind=event_kind,
            amount_cents=event_amount_cents,
            payload_json=event_payload,
        )
    )

    guard_transition("booking_draft", draft.id, draft.status, "confirmed")
    draft.status = "confirmed"
    draft.confirmed_booking_id = booking.id
    if draft.hold is not None:
        await session.delete(draft.hold)

    return booking


def _refund_as_credit(tenant: Tenant) -> bool:
    """A deposit refunded for a cancellation with enough notice goes to the client's wallet, not their card."""
    return tenant.settings_json.get("cancellationRefundMethod") == "wallet_credit"


def _cancellation_policy_for_booking(tenant: Tenant, booking: Booking) -> tuple[int, bool, datetime, bool]:
    raw_window_hours = tenant.settings_json.get("cancellationWindowHours", 24)
    cancellation_window_hours = raw_window_hours if isinstance(raw_window_hours, int) and raw_window_hours >= 0 else 24
    refund_inside_window = bool(tenant.settings_json.get("refundInsideWindow", False))
    cancellation_deadline_at = _ensure_aware(booking.starts_at) - timedelta(hours=cancellation_window_hours)
    # At the exact deadline timestamp, treat cancellations as outside the penalty window.
    is_inside_cancellation_window = datetime.now(timezone.utc) > cancellation_deadline_at
    return cancellation_window_hours, refund_inside_window, cancellation_deadline_at, is_inside_cancellation_window


def _append_manage_payment_event(
    session: AsyncSession,
    payment: Payment,
    *,
    kind: str,
    amount_cents: int,
    notes: str,
    stripe_session_id: str | None = None,
    stripe_payment_intent_id: str | None = None,
) -> None:
    session.add(
        PaymentEvent(
            tenant_id=payment.tenant_id,
            payment_id=payment.id,
            kind=kind,
            actor_type="customer",
            actor_id=None,
            display_name="Customer self-service",
            occurred_at=datetime.now(timezone.utc),
            amount_cents=amount_cents,
            notes=notes,
            stripe_session_id=stripe_session_id,
            stripe_payment_intent_id=stripe_payment_intent_id,
        )
    )


def _append_manage_booking_event(
    session: AsyncSession,
    booking: Booking,
    *,
    refunded_amount_cents: int,
    forfeited_amount_cents: int,
    is_inside_cancellation_window: bool,
    refund_inside_window: bool,
    reason: str | None,
    wallet_credited_cents: int = 0,
    processor_refund_id: str | None = None,
    processor_refund_amount_cents: int = 0,
    refund_owed_cents: int = 0,
) -> None:
    payload: dict[str, object] = {
        "actorType": "customer",
        "refundOwedCents": refund_owed_cents,
        "actorLabel": "Customer self-service",
        "reason": reason,
        "walletCreditedCents": wallet_credited_cents,
        "forfeitedAmountCents": forfeited_amount_cents,
        "isInsideCancellationWindow": is_inside_cancellation_window,
        "refundInsideWindow": refund_inside_window,
    }
    if processor_refund_id is not None:
        payload["processorRefundId"] = processor_refund_id
        payload["processorRefundAmountCents"] = processor_refund_amount_cents

    session.add(
        BookingPaymentEvent(
            tenant_id=booking.tenant_id,
            booking_id=booking.id,
            event_kind="customer_canceled",
            amount_cents=refunded_amount_cents,
            payload_json=payload,
        )
    )


def _decode_manage_booking_token(token: str) -> tuple[str, str]:
    try:
        payload = decode_token(token)
    except Exception as error:  # noqa: BLE001
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE) from error

    if payload.get("tokenType") != "customer_manage":
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)

    booking_id = payload.get("bookingId")
    tenant_id = payload.get("tenantId")
    if not isinstance(booking_id, str) or not isinstance(tenant_id, str):
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)

    return booking_id, tenant_id


async def _load_manage_booking_context(
    session: AsyncSession,
    token: str,
) -> tuple[Booking, Tenant]:
    booking_id, tenant_id = _decode_manage_booking_token(token)
    booking = await _load_booking(session, booking_id, tenant_id)
    tenant = booking.tenant if isinstance(booking.tenant, Tenant) else None
    if tenant is None:
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)
    return booking, tenant



async def list_customer_bookings(
    session: AsyncSession,
    token: str,
) -> BookingListResponse:
    """List all bookings for a customer, identified by manage token."""
    from app.services.bookings import list_bookings

    # Try to decode customerId from token; fall back to resolving from booking
    try:
        payload = decode_token(token)
    except Exception as error:  # noqa: BLE001
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE) from error

    if payload.get("tokenType") != "customer_manage":
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)

    tenant_id = payload.get("tenantId")
    if not isinstance(tenant_id, str):
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)

    customer_id = payload.get("customerId")
    if not isinstance(customer_id, str):
        # Fallback: resolve customer from the booking the token points to
        booking_id = payload.get("bookingId")
        if not isinstance(booking_id, str):
            raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)
        booking = await _load_booking(session, booking_id, tenant_id)
        customer_id = booking.customer_id

    # Load tenant to get slug
    tenant = await session.scalar(
        select(Tenant).where(Tenant.id == tenant_id)
    )
    if tenant is None:
        raise api_exception(404, "not_found", MANAGE_LINK_ERROR_MESSAGE)

    return await list_bookings(
        session,
        tenant.slug,
        status_filters=None,
        starts_at_gte=None,
        starts_at_lte=None,
        provider_id=None,
        customer_id=customer_id,
        location_id=None,
        limit=50,
        offset=0,
    )


def _build_manage_booking_response(
    booking: Booking,
    tenant: Tenant,
) -> CustomerManageBookingResponse:
    (
        cancellation_window_hours,
        refund_inside_window,
        cancellation_deadline_at,
        is_inside_cancellation_window,
    ) = _cancellation_policy_for_booking(tenant, booking)

    return CustomerManageBookingResponse(
        tenant=tenant_to_summary(tenant),
        booking=booking_to_summary(booking),
        cancellation_window_hours=cancellation_window_hours,
        refund_inside_window=refund_inside_window,
        cancellation_refund_method="wallet_credit" if _refund_as_credit(tenant) else "original_payment",
        cancellation_deadline_at=cancellation_deadline_at,
        is_inside_cancellation_window=is_inside_cancellation_window,
    )


async def create_booking_draft(
    session: AsyncSession,
    tenant_slug: str,
    payload: CreateBookingDraftRequest,
    actor: User | None = None,
) -> BookingDraftSummaryResponse:
    if payload.tenant_slug != tenant_slug:
        raise api_exception(400, "bad_request", "Tenant slug in the request body must match the route.")

    is_staff_draft = payload.booking_method == "staff_entered"
    if payload.override_availability and not is_staff_draft:
        raise api_exception(422, "validation_error", "Availability override is only allowed for staff-entered bookings.")

    tenant = await get_tenant_by_slug(session, tenant_slug)
    # Staff drafts bend availability rules and carry staff attribution, so they
    # need a signed-in team member of this business. Online drafts stay public.
    if is_staff_draft:
        await assert_tenant_permission(session, actor, tenant, "calendar.create_booking")
    service = await session.scalar(
        select(Service)
        .options(selectinload(Service.location_links))
        .where(Service.id == payload.service_id, Service.tenant_id == tenant.id, Service.is_active.is_(True))
    )
    if service is None:
        raise api_exception(404, "not_found", "Service was not found for this tenant.")

    provider = await session.scalar(
        select(Provider)
        .options(selectinload(Provider.location_links), selectinload(Provider.service_links))
        .where(Provider.id == payload.provider_id, Provider.tenant_id == tenant.id, Provider.is_active.is_(True))
    )
    if provider is None:
        raise api_exception(404, "not_found", "Provider was not found for this tenant.")

    # An override can start from a day with no openings (so the calendar has no location to
    # send). Fall back to the provider's own location so the booking is still location-scoped.
    if payload.location_id is None and payload.override_availability and provider.location_links:
        payload.location_id = sorted(link.location_id for link in provider.location_links)[0]

    add_ons = await resolve_add_ons(session, tenant.id, service.id, payload.add_on_ids)
    add_on_minutes = sum(add_on.duration_minutes for add_on in add_ons)

    start_at = _ensure_aware(payload.starts_at)
    requested_date_text = await _location_date_text(session, payload.location_id, tenant, start_at)
    availability = await list_availability(
        session=session,
        tenant_slug=tenant_slug,
        service_id=payload.service_id,
        provider_id=payload.provider_id,
        location_id=payload.location_id,
        requested_date_text=requested_date_text,
        add_on_ids=[add_on.id for add_on in add_ons],
    )
    matching_slot = next(
        (
            slot
            for slot in availability.slots
            if slot.start_at == start_at
            and slot.provider_id == payload.provider_id
            and (payload.location_id is None or slot.location_id == payload.location_id)
        ),
        None,
    )

    # Price, deposit and duration with this provider's overrides applied.
    provider_link = provider_service_link(provider, service.id)
    terms = resolve_service_terms(service, provider_link)

    resolved_start_at = start_at
    resolved_end_at = start_at + timedelta(minutes=terms.duration_minutes + add_on_minutes)
    resolved_location_id = payload.location_id

    if matching_slot is not None:
        resolved_start_at = matching_slot.start_at
        resolved_end_at = matching_slot.end_at
        resolved_location_id = matching_slot.location_id
    elif payload.override_availability and payload.booking_method == "staff_entered":
        # Staff can knowingly book outside the provider's usual scheduled hours,
        # but a real conflict (an existing booking or an active hold on this
        # provider) must still block the booking regardless of override.
        setup_buffer = timedelta(minutes=service.setup_buffer_minutes)
        cleanup_buffer = timedelta(minutes=service.cleanup_buffer_minutes)
        block_start = resolved_start_at - setup_buffer
        block_end = resolved_end_at + cleanup_buffer
        conflicting_booking = await session.scalar(
            select(Booking.id)
            .where(
                Booking.tenant_id == tenant.id,
                Booking.provider_id == payload.provider_id,
                Booking.status.in_(("confirmed", "completed")),
                Booking.starts_at < block_end,
                Booking.ends_at > block_start,
            )
            .limit(1)
        )
        conflicting_hold = None
        if conflicting_booking is None:
            conflicting_hold = await session.scalar(
                select(SlotHold.id)
                .where(
                    SlotHold.tenant_id == tenant.id,
                    SlotHold.provider_id == payload.provider_id,
                    SlotHold.expires_at > datetime.now(timezone.utc),
                    SlotHold.starts_at < block_end,
                    SlotHold.ends_at > block_start,
                )
                .limit(1)
            )
        if conflicting_booking is not None or conflicting_hold is not None:
            raise api_exception(409, "conflict", "This provider already has a conflicting appointment or hold at this time.")
    else:
        raise api_exception(409, "conflict", "The selected slot is no longer available.")

    # Reserve a room and any equipment for the full buffered window. Staff
    # overrides bend provider hours, not room/equipment capacity.
    resource_picks = await reserve_resources(
        session,
        tenant.id,
        service.id,
        resolved_location_id,
        resolved_start_at - timedelta(minutes=service.setup_buffer_minutes),
        resolved_end_at + timedelta(minutes=service.cleanup_buffer_minutes),
    )
    if resource_picks is None:
        raise api_exception(409, "conflict", "No room or equipment for this service is free at this time.")

    attribution = _attribution_columns(None if is_staff_draft else payload.attribution)
    customer = None
    if payload.customer is not None:
        assign_owner = (
            provider.user_id
            if bool(tenant.settings_json.get("onlineBookingOwnerAssignmentEnabled"))
            else None
        )
        customer = await _upsert_customer(
            session,
            tenant.id,
            payload.customer.model_dump(),
            assign_owner_user_id=assign_owner,
            source_channel="staff_entered" if is_staff_draft else "public_online",
            first_touch=attribution,
        )

    draft = BookingDraft(
        tenant_id=tenant.id,
        customer_id=customer.id if customer is not None else None,
        service_id=service.id,
        provider_id=provider.id,
        location_id=resolved_location_id,
        status="slot_held",
        booking_method="staff_entered" if is_staff_draft else "public_online",
        starts_at=resolved_start_at,
        ends_at=resolved_end_at,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=15),
        ad_consent=None if is_staff_draft else getattr(payload.attribution, "ad_consent", None),
        **attribution,
        price_cents=terms.price_cents,
        # Taken at booking per the service's payment mode, on the full visit
        # (service plus add-ons).
        deposit_cents=resolve_booking_deposit(
            service,
            provider_link,
            terms.price_cents + sum(add_on.price_cents for add_on in add_ons),
        ),
        duration_minutes=terms.duration_minutes + add_on_minutes,
        created_by_user_id=actor.id if is_staff_draft and actor is not None else None,
        notes=_clean_text(payload.notes) if is_staff_draft else None,
    )
    session.add(draft)
    await session.flush()
    track_funnel(session, draft, "booking_started")
    if is_staff_draft:
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="booking_draft",
            entity_id=draft.id,
            action="created_by_staff",
            actor=actor,
            changes={
                "startsAt": draft.starts_at.isoformat(),
                "serviceId": draft.service_id,
                "providerId": draft.provider_id,
                "overrideAvailability": payload.override_availability,
            },
        )

    # Snapshot each add-on as chosen; later catalog edits don't change it.
    for add_on in add_ons:
        session.add(
            BookingDraftAddOn(
                tenant_id=tenant.id,
                booking_draft_id=draft.id,
                add_on_id=add_on.id,
                name=add_on.name,
                price_cents=add_on.price_cents,
                duration_minutes=add_on.duration_minutes,
            )
        )

    for resource_id, quantity in resource_picks:
        session.add(
            ResourceAllocation(
                tenant_id=tenant.id,
                resource_id=resource_id,
                booking_draft_id=draft.id,
                quantity=quantity,
                starts_at=draft.starts_at - timedelta(minutes=service.setup_buffer_minutes),
                ends_at=draft.ends_at + timedelta(minutes=service.cleanup_buffer_minutes),
            )
        )

    await session.execute(
        delete(SlotHold).where(
            SlotHold.provider_id == provider.id,
            SlotHold.starts_at == draft.starts_at,
            SlotHold.ends_at == draft.ends_at,
            SlotHold.expires_at <= datetime.now(timezone.utc),
        )
    )

    session.add(
        SlotHold(
            tenant_id=tenant.id,
            provider_id=provider.id,
            starts_at=draft.starts_at,
            ends_at=draft.ends_at,
            expires_at=draft.expires_at,
            booking_draft_id=draft.id,
        )
    )
    await _attach_form_requirements(session, draft)
    try:
        await session.commit()
    except IntegrityError as error:
        await session.rollback()
        raise api_exception(409, "conflict", "The selected slot is no longer available.") from error

    hydrated_draft = await _load_booking_draft(session, draft.id, tenant.id)
    return booking_draft_to_summary(hydrated_draft)


async def get_booking_draft(
    session: AsyncSession,
    tenant_slug: str,
    booking_draft_id: str,
) -> BookingDraftSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    draft = await _load_booking_draft(session, booking_draft_id, tenant.id)
    # Reading a lapsed hold reports it as expired (so pages can show a recovery
    # message) instead of failing; changing it is still refused elsewhere.
    return booking_draft_to_summary(draft)


async def mark_financing_started(
    session: AsyncSession,
    tenant_slug: str,
    booking_draft_id: str,
) -> BookingDraftSummaryResponse:
    """Note that the customer went off to the studio's financing page. Only the first click is kept, and
    nothing about the booking or its hold changes."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    draft = await _load_booking_draft(session, booking_draft_id, tenant.id, for_update=True)
    _ensure_not_expired(draft)
    if draft.customer_id is None:
        raise api_exception(400, "bad_request", "Customer details are required before starting financing.")
    if draft.financing_started_at is None:
        draft.financing_started_at = datetime.now(timezone.utc)
        track_funnel(session, draft, "financing_started")
        await session.commit()
        draft = await _load_booking_draft(session, booking_draft_id, tenant.id)
    return booking_draft_to_summary(draft)


async def get_booking(
    session: AsyncSession,
    tenant_slug: str,
    booking_id: str,
) -> BookingSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    booking = await _load_booking(session, booking_id, tenant.id)
    return booking_to_summary(booking)


async def get_manage_booking(
    session: AsyncSession,
    token: str,
) -> CustomerManageBookingResponse:
    booking, tenant = await _load_manage_booking_context(session, token)
    return _build_manage_booking_response(booking, tenant)


async def cancel_manage_booking(
    session: AsyncSession,
    token: str,
    payload: CancelManageBookingRequest,
) -> CustomerManageBookingResponse:
    booking, tenant = await _load_manage_booking_context(session, token)
    reason = payload.reason.strip() if isinstance(payload.reason, str) and payload.reason.strip() else None

    if booking.status == "canceled":
        return _build_manage_booking_response(booking, tenant)
    if booking.status != "confirmed":
        raise api_exception(409, "conflict", "Only confirmed bookings can be canceled from this link.")

    _, refund_inside_window, _, is_inside_cancellation_window = _cancellation_policy_for_booking(tenant, booking)
    deposit_payments = [payment for payment in booking.payments if payment.amount_cents > 0 and payment.status == "succeeded"]
    requires_payment_record = booking.deposit_status in {"paid", "paid_in_full"}
    if requires_payment_record and not deposit_payments:
        raise api_exception(409, "conflict", "This booking no longer has the payment record required for cancellation.")

    refundable = requires_payment_record and (not is_inside_cancellation_window or refund_inside_window)
    credit_deposit = refundable and _refund_as_credit(tenant)
    forfeited = requires_payment_record and not refundable
    refunded_amount_cents = 0
    forfeited_amount_cents = 0
    wallet_credited_cents = 0
    refund_owed_cents = 0
    processor_refund_id: str | None = None

    guard_transition("booking", booking.id, booking.status, "canceled")
    booking.status = "canceled"
    booking.canceled_at = datetime.now(timezone.utc)
    booking.canceled_by = "customer"
    booking.cancel_reason = reason
    await record_audit(
        session,
        tenant_id=booking.tenant_id,
        entity_type="booking",
        entity_id=booking.id,
        action="booking_canceled",
        actor=None,
        changes={"by": "customer", **({"reason": reason} if reason else {})},
        notes="Customer, via manage link",
    )

    if refundable and not credit_deposit:
        for payment in deposit_payments:
            # Try processor refund first (Stripe, future Clover/Square).
            # Falls back to wallet credit if the processor isn't available.
            processor_result = await refund_payment_via_processor(
                payment=payment,
                amount_cents=payment.amount_cents,
                idempotency_key=f"cancel-manage-{booking.id}-{payment.id}",
            )

            if processor_result is not None:
                refunded_amount_cents += processor_result.amount_cents
                processor_refund_id = processor_result.processor_refund_id
                payment.status = "refunded"
                payment.deposit_status = "refunded"
                _append_manage_payment_event(
                    session,
                    payment,
                    kind="refund_processed",
                    amount_cents=processor_result.amount_cents,
                    notes=f"Refunded ${processor_result.amount_cents / 100:.2f} via {processor_result.processor} "
                          f"(refund {processor_result.processor_refund_id}). Customer canceled from the private manage link.",
                )
            elif payment.processor == "clover" and payment.processor_channel == "device":
                # Paid on the Clover device: money can only go back on the device.
                # Flag it for staff instead of crediting a wallet the client didn't ask for.
                refund_owed_cents += payment.amount_cents
                _append_manage_payment_event(
                    session,
                    payment,
                    kind="refund_owed",
                    amount_cents=payment.amount_cents,
                    notes="Customer canceled; refund this deposit on the Clover device, then record it on the booking.",
                )
            else:
                # Fall back to wallet credit
                wallet_credited_cents += payment.amount_cents
                payment.status = "refunded"
                payment.deposit_status = "refunded"
                _append_manage_payment_event(
                    session,
                    payment,
                    kind="wallet_credited",
                    amount_cents=payment.amount_cents,
                    notes="Deposit credited to customer wallet when customer canceled from the private manage link.",
                )

        if wallet_credited_cents > 0:
            await record_wallet_transaction(
                session,
                customer=booking.customer,
                amount_cents=wallet_credited_cents,
                kind="cancellation_credit",
                actor=None,
                booking_id=booking.id,
                notes="Deposit credited to wallet when customer canceled from the private manage link.",
            )
        if refund_owed_cents > 0:
            # Stays on the follow-up list until staff record the device refund.
            booking.deposit_status = "follow_up"
            booking.payment_resolution = "follow_up"
        else:
            booking.deposit_status = "refunded"
            booking.payment_resolution = "waived"
    elif credit_deposit:
        for payment in deposit_payments:
            wallet_credited_cents += payment.amount_cents
            payment.status = "refunded"
            payment.deposit_status = "refunded"
            _append_manage_payment_event(
                session,
                payment,
                kind="wallet_credited",
                amount_cents=payment.amount_cents,
                notes="Customer canceled with enough notice; deposit issued as wallet credit per the business's refund policy.",
            )
        await record_wallet_transaction(
            session,
            customer=booking.customer,
            amount_cents=wallet_credited_cents,
            kind="cancellation_credit",
            actor=None,
            booking_id=booking.id,
            notes="Deposit credited to wallet: customer canceled with enough notice.",
        )
        booking.deposit_status = "refunded"
        booking.payment_resolution = "waived"
    elif forfeited:
        for payment in deposit_payments:
            forfeited_amount_cents += payment.amount_cents
            payment.deposit_status = "forfeited"
            _append_manage_payment_event(
                session,
                payment,
                kind="deposit_forfeited",
                amount_cents=payment.amount_cents,
                notes="Customer canceled the booking inside the cancellation window; deposit was retained.",
            )
        booking.deposit_status = "forfeited"
        booking.payment_resolution = "collected"
    elif booking.deposit_status in {"unpaid", "follow_up"}:
        booking.payment_resolution = "waived"

    _append_manage_booking_event(
        session,
        booking,
        refunded_amount_cents=refunded_amount_cents,
        forfeited_amount_cents=forfeited_amount_cents,
        is_inside_cancellation_window=is_inside_cancellation_window,
        refund_inside_window=refund_inside_window,
        reason=reason,
        wallet_credited_cents=wallet_credited_cents,
        processor_refund_id=processor_refund_id,
        processor_refund_amount_cents=refunded_amount_cents,
        refund_owed_cents=refund_owed_cents,
    )

    await session.commit()
    hydrated_booking, hydrated_tenant = await _load_manage_booking_context(session, token)
    return _build_manage_booking_response(hydrated_booking, hydrated_tenant)


async def reschedule_manage_booking(
    session: AsyncSession,
    token: str,
    payload: RescheduleManageBookingRequest,
) -> CustomerManageBookingResponse:
    booking, tenant = await _load_manage_booking_context(session, token)

    if booking.status != "confirmed":
        raise api_exception(409, "conflict", "Only confirmed bookings can be rescheduled from this link.")

    new_starts_at = _ensure_aware(payload.starts_at)
    duration = booking.ends_at - booking.starts_at
    new_ends_at = new_starts_at + duration

    # Verify the new slot is available
    requested_date_text = await _location_date_text(session, booking.location_id, tenant, new_starts_at)
    availability = await list_availability(
        session=session,
        tenant_slug=tenant.slug,
        service_id=booking.service_id,
        provider_id=booking.provider_id,
        location_id=booking.location_id,
        requested_date_text=requested_date_text,
        exclude_booking_id=booking.id,
    )
    matching_slot = next(
        (
            slot
            for slot in availability.slots
            if slot.start_at == new_starts_at
            and slot.provider_id == booking.provider_id
            and (booking.location_id is None or slot.location_id == booking.location_id)
        ),
        None,
    )
    if matching_slot is None:
        raise api_exception(409, "conflict", "The selected time slot is no longer available.")

    # Swap the booking's room/equipment reservation to the new time.
    setup_buffer = timedelta(minutes=booking.service.setup_buffer_minutes)
    cleanup_buffer = timedelta(minutes=booking.service.cleanup_buffer_minutes)
    resource_picks = await reserve_resources(
        session,
        booking.tenant_id,
        booking.service_id,
        booking.location_id,
        new_starts_at - setup_buffer,
        new_ends_at + cleanup_buffer,
        exclude_booking_id=booking.id,
    )
    if resource_picks is None:
        raise api_exception(409, "conflict", "The selected time slot is no longer available.")
    await session.execute(
        delete(ResourceAllocation).where(
            ResourceAllocation.tenant_id == booking.tenant_id,
            ResourceAllocation.booking_id == booking.id,
        )
    )
    for resource_id, quantity in resource_picks:
        session.add(
            ResourceAllocation(
                tenant_id=booking.tenant_id,
                resource_id=resource_id,
                booking_id=booking.id,
                quantity=quantity,
                starts_at=new_starts_at - setup_buffer,
                ends_at=new_ends_at + cleanup_buffer,
            )
        )

    # Moving the time keeps the booking confirmed (checked above); it is not a
    # lifecycle transition, so there is no state-machine guard here.
    old_starts_at = booking.starts_at
    if booking.rescheduled_from_starts_at is None:
        booking.rescheduled_from_starts_at = old_starts_at
    booking.reschedule_count = (booking.reschedule_count or 0) + 1
    booking.starts_at = new_starts_at
    booking.ends_at = new_ends_at

    reason = payload.reason.strip() if isinstance(payload.reason, str) and payload.reason.strip() else None
    session.add(
        BookingPaymentEvent(
            tenant_id=booking.tenant_id,
            booking_id=booking.id,
            event_kind="customer_rescheduled",
            amount_cents=0,
            payload_json={
                "actorType": "customer",
                "actorLabel": "Customer self-service",
                "reason": reason,
                "previousStartsAt": old_starts_at.isoformat(),
                "newStartsAt": new_starts_at.isoformat(),
            },
        )
    )

    await session.commit()
    hydrated_booking, hydrated_tenant = await _load_manage_booking_context(session, token)
    return _build_manage_booking_response(hydrated_booking, hydrated_tenant)


async def update_booking_draft(
    session: AsyncSession,
    tenant_slug: str,
    booking_draft_id: str,
    payload: UpdateBookingDraftRequest,
) -> BookingDraftSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    draft = await _load_booking_draft(session, booking_draft_id, tenant.id)
    _ensure_not_expired(draft)

    if payload.customer_id is not None:
        customer = await session.scalar(
            select(Customer).where(Customer.id == payload.customer_id, Customer.tenant_id == draft.tenant_id)
        )
        if customer is None:
            raise api_exception(404, "not_found", "Customer was not found for this tenant.")
        draft.customer_id = customer.id
        draft.customer = customer

    if payload.customer is not None:
        assign_owner: str | None = None
        if bool(tenant.settings_json.get("onlineBookingOwnerAssignmentEnabled")):
            provider = await session.scalar(
                select(Provider).where(Provider.id == draft.provider_id, Provider.tenant_id == draft.tenant_id)
            )
            assign_owner = provider.user_id if provider is not None else None
        customer = await _upsert_customer(
            session,
            draft.tenant_id,
            payload.customer.model_dump(),
            assign_owner_user_id=assign_owner,
            first_touch={name: getattr(draft, name) for name, _ in _ATTRIBUTION_FIELDS},
        )
        draft.customer_id = customer.id
        draft.customer = customer

        track_funnel(session, draft, "contact_details_saved", intake_timing=payload.intake_completion_timing)

    if payload.intake_completion_timing is not None:
        if draft.customer_id is None and payload.customer is None:
            raise api_exception(400, "bad_request", "Customer details are required before choosing intake timing.")
        await _upsert_intake_plan(session, tenant, draft, payload.intake_completion_timing)

    await session.commit()
    hydrated_draft = await _load_booking_draft(session, booking_draft_id, tenant.id)
    return booking_draft_to_summary(hydrated_draft)


async def _cancel_pending_draft_payments(
    session: AsyncSession,
    draft: BookingDraft,
    *,
    event_kind: str,
    notes: str,
    actor: User | None,
) -> list[Payment]:
    """Cancel open checkout payments for a draft that will never confirm.

    Appends a compensating event per payment; processor sessions are closed
    by the caller after commit.
    """
    pending = (
        await session.scalars(
            select(Payment).where(
                Payment.tenant_id == draft.tenant_id,
                Payment.booking_draft_id == draft.id,
                Payment.status == "pending",
            )
        )
    ).all()
    now = datetime.now(timezone.utc)
    for payment in pending:
        payment.status = "canceled"
        session.add(
            PaymentEvent(
                tenant_id=payment.tenant_id,
                payment_id=payment.id,
                kind=event_kind,
                actor_type="user" if actor is not None else "system",
                actor_id=actor.id if actor is not None else None,
                display_name=actor.name if actor is not None else "Hold expiry sweep",
                occurred_at=now,
                amount_cents=payment.amount_cents,
                notes=notes,
                stripe_session_id=payment.checkout_session_id,
            )
        )
    return list(pending)


async def _end_draft_hold(
    session: AsyncSession,
    draft: BookingDraft,
    *,
    new_status: str,
) -> None:
    """Move a draft to a terminal status and free its slot and resources."""
    guard_transition("booking_draft", draft.id, draft.status, new_status)
    draft.status = new_status
    await session.execute(
        delete(SlotHold).where(SlotHold.tenant_id == draft.tenant_id, SlotHold.booking_draft_id == draft.id)
    )
    await session.execute(
        delete(ResourceAllocation).where(
            ResourceAllocation.tenant_id == draft.tenant_id,
            ResourceAllocation.booking_draft_id == draft.id,
            ResourceAllocation.booking_id.is_(None),
        )
    )


async def release_booking_draft(
    session: AsyncSession,
    tenant_slug: str,
    booking_draft_id: str,
    payload: ReleaseBookingDraftRequest,
    actor: User,
) -> BookingDraftSummaryResponse:
    """Staff give up a held slot (customer changed their mind, wrong time...)."""
    from app.services.payment_processor import expire_stripe_checkout_session_quietly

    tenant = await get_tenant_by_slug(session, tenant_slug)
    draft = await _load_booking_draft(session, booking_draft_id, tenant.id, for_update=True)

    if draft.status == "canceled":
        return booking_draft_to_summary(draft)
    if draft.status == "confirmed" or draft.confirmed_booking_id is not None:
        raise api_exception(409, "conflict", "This booking is already confirmed; cancel the booking instead.")
    if draft.status not in ACTIVE_DRAFT_STATUSES and draft.status != "expired":
        raise api_exception(409, "conflict", f"A {draft.status} hold cannot be released.")

    reason = _clean_text(payload.reason)
    previous_status = draft.status
    if draft.status == "expired":
        # Already off the calendar; record that staff closed it out so a late
        # payment is refunded rather than booked.
        guard_transition("booking_draft", draft.id, draft.status, "canceled")
        draft.status = "canceled"
    else:
        await _end_draft_hold(session, draft, new_status="canceled")
    canceled_payments = await _cancel_pending_draft_payments(
        session,
        draft,
        event_kind="checkout_expired",
        notes="Payment link closed because staff released the held slot.",
        actor=actor,
    )
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="booking_draft",
        entity_id=draft.id,
        action="released_by_staff",
        actor=actor,
        changes={"previousStatus": previous_status, "status": "canceled"},
        notes=reason,
    )
    session_ids = [p.checkout_session_id for p in canceled_payments if p.checkout_session_id]
    await session.commit()

    # Close processor sessions after commit so the customer can't pay for a
    # released slot. Failures are logged; a late payment is reconciled later.
    for session_id in session_ids:
        await expire_stripe_checkout_session_quietly(session_id)

    hydrated = await _load_booking_draft(session, booking_draft_id, tenant.id)
    return booking_draft_to_summary(hydrated)


async def confirm_booking_draft(
    session: AsyncSession,
    tenant_slug: str,
    booking_draft_id: str,
) -> BookingSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    draft = await _load_booking_draft(session, booking_draft_id, tenant.id)

    if draft.confirmed_booking_id is not None:
        booking = await _load_booking(session, draft.confirmed_booking_id, tenant.id)
        return booking_to_summary(booking)

    _ensure_not_expired(draft)

    if _has_pending_pre_booking_requirements(draft):
        if draft.status != "awaiting_form":
            guard_transition("booking_draft", draft.id, draft.status, "awaiting_form")
            draft.status = "awaiting_form"
            await session.commit()
        raise api_exception(400, "bad_request", "Complete required forms before confirming the booking.")

    if draft.customer_id is None or draft.customer is None:
        raise api_exception(400, "bad_request", "Customer details are required before confirming the booking.")

    if draft.deposit_cents > 0:
        guard_transition("booking_draft", draft.id, draft.status, "awaiting_payment")
        draft.status = "awaiting_payment"
        await session.commit()
        raise api_exception(409, "conflict", "Deposit checkout is not yet implemented for this booking.")

    booking = await _promote_draft_to_booking(
        session,
        draft,
        deposit_status="not_required",
        payment_resolution="waived",
        event_kind="deposit_not_required",
        event_amount_cents=0,
        event_payload={
            "bookingDraftId": draft.id,
            "bookingMethod": draft.booking_method,
        },
    )

    await session.commit()
    hydrated_booking = await _load_booking(session, booking.id, tenant.id)
    return booking_to_summary(hydrated_booking)
