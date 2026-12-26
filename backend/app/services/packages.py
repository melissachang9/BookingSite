"""Packages and prepaid credits (slice 1: catalog, versioning, selling, the credit ledger).

A package grants credits for real services. Credits live in an append-only ledger (`CreditEvent`): what a client
has left is the sum of events, never a counter someone edits. Editing a package after anyone bought it creates a
new version, so earlier buyers keep exactly what they paid for.
"""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.http import api_exception
from app.db.models import (
    CreditEvent,
    Customer,
    CustomerPackage,
    Package,
    PackageVersion,
    PackageVersionItem,
    Payment,
    PaymentEvent,
    Service,
    ServiceAddOn,
    ServiceGroup,
    ServiceGroupMember,
    User,
)
from app.schemas.packages import (
    CreatePackageRequest,
    CreateServiceGroupRequest,
    CreditLineResponse,
    CustomerPackageListResponse,
    CustomerPackageResponse,
    PackageItemInput,
    PackageItemResponse,
    PackageListResponse,
    PackageResponse,
    PackageVersionResponse,
    SellPackageRequest,
    ServiceGroupListResponse,
    ServiceGroupResponse,
    UpdatePackageRequest,
    UpdatePackageResponse,
    UpdateServiceGroupRequest,
    VoidCustomerPackageRequest,
)
from app.services.audit import ActorRef, record_audit
from app.services.tenants import get_tenant_by_slug, tenant_currency

# Version fields a buyer pays for. A change to any of them after a sale makes a new version.
VERSIONED_FIELDS = (
    "price_cents",
    "compare_at_price_cents",
    "expiry_months",
    "deposit_waived",
    "card_required",
    "min_days_between",
    "sell_from",
    "sell_until",
    "link_only",
    "per_client_limit",
)

# Allowed status moves. A package that has never been published is a draft; it can be stopped and restarted.
STATUS_MOVES = {"draft": {"selling"}, "selling": {"stopped"}, "stopped": {"selling"}}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime | None) -> datetime | None:
    """SQLite hands datetimes back without a zone; everything here is UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _comparable(value: object) -> object:
    return _aware(value) if isinstance(value, datetime) else value


def add_months(start: datetime, months: int) -> datetime:
    """Calendar months, clamping the day (Jan 31 + 1 month = Feb 28)."""
    month_index = start.month - 1 + months
    year = start.year + month_index // 12
    month = month_index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return start.replace(year=year, month=month, day=day)


# --- Service groups ---------------------------------------------------------


async def _services_by_id(session: AsyncSession, tenant_id: str, service_ids: list[str]) -> dict[str, Service]:
    unique = list(dict.fromkeys(service_ids))
    rows = (
        await session.scalars(select(Service).where(Service.tenant_id == tenant_id, Service.id.in_(unique)))
    ).all()
    found = {service.id: service for service in rows}
    missing = [service_id for service_id in unique if service_id not in found]
    if missing:
        raise api_exception(422, "validation_error", "One or more services were not found for this business.")
    return found


async def _group_response(session: AsyncSession, group: ServiceGroup) -> ServiceGroupResponse:
    members = (
        await session.scalars(select(ServiceGroupMember).where(ServiceGroupMember.group_id == group.id))
    ).all()
    services = (
        (await session.scalars(select(Service).where(Service.id.in_([m.service_id for m in members])))).all()
        if members
        else []
    )
    services.sort(key=lambda s: s.name.lower())
    return ServiceGroupResponse(
        id=group.id,
        name=group.name,
        service_ids=[s.id for s in services],
        service_names=[s.name for s in services],
    )


async def _assert_group_name_free(session: AsyncSession, tenant_id: str, name: str, except_id: str | None = None) -> None:
    rows = (
        await session.scalars(
            select(ServiceGroup).where(ServiceGroup.tenant_id == tenant_id, ServiceGroup.archived_at.is_(None))
        )
    ).all()
    if any(g.id != except_id and g.name.lower() == name.lower() for g in rows):
        raise api_exception(409, "service_group_exists", "A service group with that name already exists.")


async def _load_group(session: AsyncSession, tenant_id: str, group_id: str) -> ServiceGroup:
    group = await session.scalar(select(ServiceGroup).where(ServiceGroup.tenant_id == tenant_id, ServiceGroup.id == group_id))
    if group is None:
        raise api_exception(404, "not_found", "Service group was not found.")
    return group


async def list_service_groups(session: AsyncSession, tenant_slug: str) -> ServiceGroupListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    groups = (
        await session.scalars(
            select(ServiceGroup)
            .where(ServiceGroup.tenant_id == tenant.id, ServiceGroup.archived_at.is_(None))
            .order_by(ServiceGroup.name)
        )
    ).all()
    return ServiceGroupListResponse(items=[await _group_response(session, g) for g in groups])


async def create_service_group(
    session: AsyncSession, tenant_slug: str, payload: CreateServiceGroupRequest, actor: User
) -> ServiceGroupResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    name = " ".join(payload.name.split())
    await _assert_group_name_free(session, tenant.id, name)
    await _services_by_id(session, tenant.id, payload.service_ids)
    group = ServiceGroup(tenant_id=tenant.id, name=name)
    session.add(group)
    await session.flush()
    for service_id in dict.fromkeys(payload.service_ids):
        session.add(ServiceGroupMember(tenant_id=tenant.id, group_id=group.id, service_id=service_id))
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="service_group",
        entity_id=group.id,
        action="create",
        actor=actor_ref,
        changes={"name": {"from": None, "to": name}, "serviceIds": {"from": [], "to": list(dict.fromkeys(payload.service_ids))}},
    )
    await session.commit()
    return await _group_response(session, group)


async def update_service_group(
    session: AsyncSession, tenant_slug: str, group_id: str, payload: UpdateServiceGroupRequest, actor: User
) -> ServiceGroupResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    group = await _load_group(session, tenant.id, group_id)
    changes: dict[str, object] = {}

    if payload.name is not None:
        name = " ".join(payload.name.split())
        if name != group.name:
            await _assert_group_name_free(session, tenant.id, name, except_id=group.id)
            changes["name"] = {"from": group.name, "to": name}
            group.name = name
    if payload.service_ids is not None:
        wanted = list(dict.fromkeys(payload.service_ids))
        await _services_by_id(session, tenant.id, wanted)
        members = (await session.scalars(select(ServiceGroupMember).where(ServiceGroupMember.group_id == group.id))).all()
        current = sorted(m.service_id for m in members)
        if current != sorted(wanted):
            changes["serviceIds"] = {"from": current, "to": sorted(wanted)}
            for member in members:
                if member.service_id not in wanted:
                    await session.delete(member)
            for service_id in wanted:
                if service_id not in current:
                    session.add(ServiceGroupMember(tenant_id=tenant.id, group_id=group.id, service_id=service_id))
    if payload.archived is not None and payload.archived != (group.archived_at is not None):
        group.archived_at = _now() if payload.archived else None
        group.archived_by_user_id = actor_ref.id if payload.archived else None
        changes["archived"] = {"from": not payload.archived, "to": payload.archived}

    if changes:
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="service_group",
            entity_id=group.id,
            action="update",
            actor=actor_ref,
            changes=changes,
        )
    await session.commit()
    return await _group_response(session, group)


# --- Packages ---------------------------------------------------------------


def _current_version(package: Package) -> PackageVersion:
    return max(package.versions, key=lambda v: v.version_number)


async def _load_package(session: AsyncSession, tenant_id: str, package_id: str) -> Package:
    package = await session.scalar(
        select(Package)
        .where(Package.tenant_id == tenant_id, Package.id == package_id)
        .options(selectinload(Package.versions).selectinload(PackageVersion.items))
    )
    if package is None:
        raise api_exception(404, "not_found", "Package was not found.")
    return package


async def _validate_items(session: AsyncSession, tenant_id: str, items: list[PackageItemInput]) -> None:
    group_ids = [item.service_group_id for item in items]
    if len(set(group_ids)) != len(group_ids):
        raise api_exception(422, "validation_error", "Each service group can appear only once in a package.")
    groups = (
        await session.scalars(
            select(ServiceGroup).where(
                ServiceGroup.tenant_id == tenant_id, ServiceGroup.id.in_(group_ids), ServiceGroup.archived_at.is_(None)
            )
        )
    ).all()
    if len(groups) != len(set(group_ids)):
        raise api_exception(422, "validation_error", "One or more service groups were not found.")
    add_on_ids = {add_on_id for item in items for add_on_id in item.included_add_on_ids}
    if add_on_ids:
        found = (
            await session.scalars(
                select(ServiceAddOn.id).where(ServiceAddOn.tenant_id == tenant_id, ServiceAddOn.id.in_(add_on_ids))
            )
        ).all()
        if len(set(found)) != len(add_on_ids):
            raise api_exception(422, "validation_error", "One or more included add-ons were not found.")


def _item_key(group_id: str, quantity: int, add_on_ids: list[str]) -> tuple[str, int, tuple[str, ...]]:
    return (group_id, quantity, tuple(sorted(set(add_on_ids))))


def _add_items(session: AsyncSession, tenant_id: str, version: PackageVersion, items: list[PackageItemInput]) -> None:
    for item in items:
        session.add(
            PackageVersionItem(
                tenant_id=tenant_id,
                version_id=version.id,
                service_group_id=item.service_group_id,
                quantity=item.quantity,
                included_add_on_ids=sorted(set(item.included_add_on_ids)),
            )
        )


async def _package_response(session: AsyncSession, package: Package) -> PackageResponse:
    version = _current_version(package)
    group_ids = [item.service_group_id for item in version.items]
    names = {
        g.id: g.name
        for g in (await session.scalars(select(ServiceGroup).where(ServiceGroup.id.in_(group_ids)))).all()
    } if group_ids else {}
    return PackageResponse(
        id=package.id,
        name=package.name,
        description=package.description,
        status=package.status,
        created_at=package.created_at,
        updated_at=package.updated_at,
        current_version=PackageVersionResponse(
            id=version.id,
            version_number=version.version_number,
            price_cents=version.price_cents,
            compare_at_price_cents=version.compare_at_price_cents,
            expiry_months=version.expiry_months,
            deposit_waived=version.deposit_waived,
            card_required=version.card_required,
            min_days_between=version.min_days_between,
            sell_from=version.sell_from,
            sell_until=version.sell_until,
            link_only=version.link_only,
            per_client_limit=version.per_client_limit,
            frozen_at=version.frozen_at,
            items=[
                PackageItemResponse(
                    id=item.id,
                    service_group_id=item.service_group_id,
                    service_group_name=names.get(item.service_group_id, ""),
                    quantity=item.quantity,
                    included_add_on_ids=list(item.included_add_on_ids or []),
                )
                for item in sorted(version.items, key=lambda i: names.get(i.service_group_id, ""))
            ],
        ),
    )


async def list_packages(session: AsyncSession, tenant_slug: str) -> PackageListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    packages = (
        await session.scalars(
            select(Package)
            .where(Package.tenant_id == tenant.id)
            .options(selectinload(Package.versions).selectinload(PackageVersion.items))
            .order_by(Package.created_at, Package.name)
        )
    ).all()
    return PackageListResponse(items=[await _package_response(session, p) for p in packages])


async def get_package(session: AsyncSession, tenant_slug: str, package_id: str) -> PackageResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    return await _package_response(session, await _load_package(session, tenant.id, package_id))


async def create_package(
    session: AsyncSession, tenant_slug: str, payload: CreatePackageRequest, actor: User
) -> PackageResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    await _validate_items(session, tenant.id, payload.items)

    package = Package(
        tenant_id=tenant.id,
        name=" ".join(payload.name.split()),
        description=(payload.description or "").strip() or None,
        status="draft",
        created_by_user_id=actor_ref.id,
    )
    session.add(package)
    await session.flush()
    version = PackageVersion(
        tenant_id=tenant.id,
        package_id=package.id,
        version_number=1,
        created_by_user_id=actor_ref.id,
        **{field: getattr(payload, field) for field in VERSIONED_FIELDS},
    )
    session.add(version)
    await session.flush()
    _add_items(session, tenant.id, version, payload.items)
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="package",
        entity_id=package.id,
        action="create",
        actor=actor_ref,
        changes={"name": {"from": None, "to": package.name}, "priceCents": {"from": None, "to": version.price_cents}},
    )
    await session.commit()
    return await _package_response(session, await _load_package(session, tenant.id, package.id))


async def update_package(
    session: AsyncSession, tenant_slug: str, package_id: str, payload: UpdatePackageRequest, actor: User
) -> UpdatePackageResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    package = await _load_package(session, tenant.id, package_id)
    version = _current_version(package)
    sent = payload.model_fields_set
    changes: dict[str, object] = {}

    # The name and description are labels, so they save in place whatever has been sold.
    if "name" in sent and payload.name is not None:
        name = " ".join(payload.name.split())
        if name != package.name:
            changes["name"] = {"from": package.name, "to": name}
            package.name = name
    if "description" in sent:
        description = (payload.description or "").strip() or None
        if description != package.description:
            changes["description"] = {"from": package.description, "to": description}
            package.description = description

    new_terms: dict[str, object] = {}
    for field in VERSIONED_FIELDS:
        if field in sent:
            value = getattr(payload, field)
            if _comparable(value) != _comparable(getattr(version, field)):
                new_terms[field] = value
    items_changed = False
    if payload.items is not None:
        await _validate_items(session, tenant.id, payload.items)
        existing = sorted(_item_key(i.service_group_id, i.quantity, list(i.included_add_on_ids or [])) for i in version.items)
        wanted = sorted(_item_key(i.service_group_id, i.quantity, i.included_add_on_ids) for i in payload.items)
        items_changed = existing != wanted

    effective_from = new_terms.get("sell_from", version.sell_from)
    effective_until = new_terms.get("sell_until", version.sell_until)
    if effective_from is not None and effective_until is not None and _aware(effective_until) <= _aware(effective_from):
        raise api_exception(422, "validation_error", "The sell-until date must be after the sell-from date.")

    new_version_created = False
    if new_terms or items_changed:
        if version.frozen_at is None:
            target = version
            if items_changed:
                for item in list(version.items):
                    await session.delete(item)
                await session.flush()
        else:
            target = PackageVersion(
                tenant_id=tenant.id,
                package_id=package.id,
                version_number=version.version_number + 1,
                created_by_user_id=actor_ref.id,
                **{field: getattr(version, field) for field in VERSIONED_FIELDS},
            )
            session.add(target)
            await session.flush()
            new_version_created = True
            if not items_changed:
                _add_items(
                    session,
                    tenant.id,
                    target,
                    [
                        PackageItemInput(
                            service_group_id=i.service_group_id,
                            quantity=i.quantity,
                            included_add_on_ids=list(i.included_add_on_ids or []),
                        )
                        for i in version.items
                    ],
                )
        for field, value in new_terms.items():
            changes[field] = {"from": getattr(version, field), "to": value}
            setattr(target, field, value)
        if items_changed:
            _add_items(session, tenant.id, target, payload.items or [])
            changes["items"] = {"changed": True}
        if new_version_created:
            changes["newVersion"] = {"from": version.version_number, "to": target.version_number}

    if changes:
        await record_audit(
            session,
            tenant_id=tenant.id,
            entity_type="package",
            entity_id=package.id,
            action="update",
            actor=actor_ref,
            changes=changes,
        )
    tenant_id, saved_package_id = tenant.id, package.id
    await session.commit()
    session.expire_all()
    response = await _package_response(session, await _load_package(session, tenant_id, saved_package_id))
    return UpdatePackageResponse(**response.model_dump(), new_version_created=new_version_created)


async def set_package_status(
    session: AsyncSession, tenant_slug: str, package_id: str, status: str, actor: User
) -> PackageResponse:
    """Start or stop selling. Stopping hides it from sale and never touches credits people already own."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    package = await _load_package(session, tenant.id, package_id)
    if status not in STATUS_MOVES.get(package.status, set()):
        raise api_exception(409, "invalid_status_change", f"A {package.status} package cannot move to {status}.")
    previous = package.status
    package.status = status
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="package",
        entity_id=package.id,
        action="set_status",
        actor=actor_ref,
        changes={"status": {"from": previous, "to": status}},
    )
    await session.commit()
    return await _package_response(session, await _load_package(session, tenant.id, package.id))


# --- A client's credits -----------------------------------------------------


async def _load_customer(session: AsyncSession, tenant_id: str, customer_id: str, *, lock: bool = False) -> Customer:
    query = select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
    if lock:
        query = query.with_for_update()
    customer = await session.scalar(query)
    if customer is None:
        raise api_exception(404, "not_found", "Customer was not found for this tenant.")
    return customer


def credit_remaining(events: list[CreditEvent]) -> int:
    """Credits left on a line: the sum of its events. This is the only way a balance is ever derived."""
    return sum(event.quantity for event in events)


def reserved_held(events: list[CreditEvent]) -> int:
    """Credits currently set aside for upcoming bookings: reserved, minus released or turned into a used visit."""
    return sum(1 for e in events if e.kind == "reserved") - sum(1 for e in events if e.kind in ("released", "redeemed"))


def _is_voided(events: list[CreditEvent]) -> bool:
    return any(event.kind == "voided" for event in events)


async def _customer_package_responses(
    session: AsyncSession, purchases: list[CustomerPackage]
) -> list[CustomerPackageResponse]:
    if not purchases:
        return []
    events = (
        await session.scalars(
            select(CreditEvent).where(CreditEvent.customer_package_id.in_([p.id for p in purchases]))
        )
    ).all()
    by_item: dict[str, list[CreditEvent]] = defaultdict(list)
    by_purchase: dict[str, list[CreditEvent]] = defaultdict(list)
    for event in events:
        by_item[event.version_item_id].append(event)
        by_purchase[event.customer_package_id].append(event)
    versions = {
        v.id: v
        for v in (
            await session.scalars(
                select(PackageVersion)
                .where(PackageVersion.id.in_({p.version_id for p in purchases}))
                .options(selectinload(PackageVersion.items))
            )
        ).all()
    }
    group_names = {
        g.id: g.name
        for g in (
            await session.scalars(
                select(ServiceGroup).where(
                    ServiceGroup.id.in_({i.service_group_id for v in versions.values() for i in v.items})
                )
            )
        ).all()
    }
    package_names = {
        p.id: p.name
        for p in (await session.scalars(select(Package).where(Package.id.in_({p.package_id for p in purchases})))).all()
    }
    now = _now()
    responses: list[CustomerPackageResponse] = []
    for purchase in purchases:
        version = versions[purchase.version_id]
        lines: list[CreditLineResponse] = []
        for item in sorted(version.items, key=lambda i: group_names.get(i.service_group_id, "")):
            line_events = by_item.get(item.id, [])
            lines.append(
                CreditLineResponse(
                    item_id=item.id,
                    service_group_id=item.service_group_id,
                    service_group_name=group_names.get(item.service_group_id, ""),
                    included_add_on_ids=list(item.included_add_on_ids or []),
                    total=sum(e.quantity for e in line_events if e.kind == "granted"),
                    remaining=credit_remaining(line_events),
                    reserved=reserved_held(line_events),
                    used=sum(1 for e in line_events if e.kind == "redeemed"),
                )
            )
        expires_at = _aware(purchase.expires_at)
        if _is_voided(by_purchase.get(purchase.id, [])):
            status = "voided"
        elif expires_at is not None and expires_at <= now and any(l.remaining > 0 for l in lines):
            status = "expired"
        elif all(l.remaining <= 0 for l in lines):
            status = "used_up"
        else:
            status = "active"
        responses.append(
            CustomerPackageResponse(
                id=purchase.id,
                package_id=purchase.package_id,
                package_name=package_names.get(purchase.package_id, ""),
                version_number=version.version_number,
                purchased_at=_aware(purchase.purchased_at),
                expires_at=expires_at,
                source=purchase.source,
                is_test=purchase.is_test,
                payment_id=purchase.payment_id,
                status=status,
                lines=lines,
            )
        )
    return responses


async def list_customer_packages(
    session: AsyncSession, tenant_slug: str, customer_id: str
) -> CustomerPackageListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    await _load_customer(session, tenant.id, customer_id)
    purchases = (
        await session.scalars(
            select(CustomerPackage)
            .where(CustomerPackage.tenant_id == tenant.id, CustomerPackage.customer_id == customer_id)
            .order_by(CustomerPackage.purchased_at.desc())
        )
    ).all()
    return CustomerPackageListResponse(items=await _customer_package_responses(session, list(purchases)))


async def grant_package_credits(
    session: AsyncSession,
    *,
    tenant_id: str,
    customer: Customer,
    package: Package,
    version: PackageVersion,
    payment: Payment | None,
    source: str,
    actor: ActorRef | None,
    is_test: bool = False,
) -> CustomerPackage:
    """Turn a paid package into credits on the client's profile. The caller owns the transaction, so the payment
    record and the credits commit together or not at all. Storefront purchases use this too."""
    now = _now()
    purchase = CustomerPackage(
        tenant_id=tenant_id,
        customer_id=customer.id,
        package_id=package.id,
        version_id=version.id,
        payment_id=payment.id if payment is not None else None,
        source=source,
        sold_by_user_id=actor.id if actor is not None else None,
        purchased_at=now,
        expires_at=add_months(now, version.expiry_months) if version.expiry_months else None,
        is_test=is_test,
    )
    session.add(purchase)
    await session.flush()
    for item in version.items:
        session.add(
            CreditEvent(
                tenant_id=tenant_id,
                customer_package_id=purchase.id,
                version_item_id=item.id,
                kind="granted",
                quantity=item.quantity,
                actor_type="user" if actor is not None else "system",
                actor_id=actor.id if actor is not None else None,
                actor_name=actor.name if actor is not None else None,
                occurred_at=now,
            )
        )
    # From the first sale on, this version's price, contents and rules are fixed.
    if version.frozen_at is None:
        version.frozen_at = now
    return purchase


async def sell_package_to_customer(
    session: AsyncSession, tenant_slug: str, customer_id: str, payload: SellPackageRequest, actor: User
) -> CustomerPackageResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    # Locked so two simultaneous sales cannot both slip past a per-client limit.
    customer = await _load_customer(session, tenant.id, customer_id, lock=True)
    package = await _load_package(session, tenant.id, payload.package_id)
    version = _current_version(package)
    now = _now()

    if package.status != "selling":
        raise api_exception(409, "package_not_for_sale", "This package is not on sale. Start selling it first.")
    if version.sell_from is not None and _aware(version.sell_from) > now:
        raise api_exception(409, "package_not_for_sale", "This package is not on sale yet.")
    if version.sell_until is not None and _aware(version.sell_until) <= now:
        raise api_exception(409, "package_not_for_sale", "This package is no longer on sale.")

    if version.per_client_limit is not None:
        existing = (
            await session.scalars(
                select(CustomerPackage).where(
                    CustomerPackage.tenant_id == tenant.id,
                    CustomerPackage.customer_id == customer.id,
                    CustomerPackage.package_id == package.id,
                )
            )
        ).all()
        voided_ids = set(
            (
                await session.scalars(
                    select(CreditEvent.customer_package_id).where(
                        CreditEvent.customer_package_id.in_([p.id for p in existing] or [""]),
                        CreditEvent.kind == "voided",
                    )
                )
            ).all()
        )
        if len([p for p in existing if p.id not in voided_ids]) >= version.per_client_limit:
            raise api_exception(
                409, "package_limit_reached", "This client has already bought the most they can of this package."
            )

    payment = Payment(
        tenant_id=tenant.id,
        customer_id=customer.id,
        status="succeeded",
        deposit_status="not_required",
        amount_cents=version.price_cents,
        currency=tenant_currency(tenant),
        payment_method_type=payload.payment_method,
        checkout_session_kind="package_purchase",
        external_reference=(payload.external_reference or "").strip() or None,
    )
    session.add(payment)
    await session.flush()
    session.add(
        PaymentEvent(
            tenant_id=tenant.id,
            payment_id=payment.id,
            kind="package_purchase_recorded",
            actor_type="user",
            actor_id=actor_ref.id,
            display_name=actor_ref.name,
            occurred_at=now,
            amount_cents=version.price_cents,
            notes=f"Package: {package.name} (version {version.version_number})",
        )
    )
    purchase = await grant_package_credits(
        session,
        tenant_id=tenant.id,
        customer=customer,
        package=package,
        version=version,
        payment=payment,
        source="staff",
        actor=actor_ref,
        is_test=payload.is_test,
    )
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="customer_package",
        entity_id=purchase.id,
        action="sell",
        actor=actor_ref,
        changes={
            "packageId": {"from": None, "to": package.id},
            "versionNumber": {"from": None, "to": version.version_number},
            "customerId": {"from": None, "to": customer.id},
            "amountCents": {"from": None, "to": version.price_cents},
            "paymentMethod": {"from": None, "to": payload.payment_method},
            "isTest": {"from": None, "to": payload.is_test},
        },
    )
    purchase_id = purchase.id
    await session.commit()
    session.expire_all()
    stored = await session.scalar(select(CustomerPackage).where(CustomerPackage.id == purchase_id))
    return (await _customer_package_responses(session, [stored]))[0]


async def void_customer_package(
    session: AsyncSession, tenant_slug: str, customer_package_id: str, payload: VoidCustomerPackageRequest, actor: User
) -> CustomerPackageResponse:
    """Cancel a mistaken or test sale. Whatever credits are left are taken back by compensating events; used
    credits stay in the history. This does not move money: refund the payment from Payments if cash is owed back."""
    tenant = await get_tenant_by_slug(session, tenant_slug)
    actor_ref = ActorRef.from_user(actor)
    purchase = await session.scalar(
        select(CustomerPackage)
        .where(CustomerPackage.tenant_id == tenant.id, CustomerPackage.id == customer_package_id)
        .with_for_update()
    )
    if purchase is None:
        raise api_exception(404, "not_found", "That package purchase was not found.")
    events = (
        await session.scalars(select(CreditEvent).where(CreditEvent.customer_package_id == purchase.id))
    ).all()
    if _is_voided(list(events)):
        raise api_exception(409, "already_voided", "This purchase has already been voided.")

    by_item: dict[str, list[CreditEvent]] = defaultdict(list)
    for event in events:
        by_item[event.version_item_id].append(event)
    if any(reserved_held(line) > 0 for line in by_item.values()):
        raise api_exception(
            409, "credits_reserved", "Some credits are held for upcoming bookings. Cancel those bookings first."
        )

    now = _now()
    taken_back = 0
    for item_id, line in by_item.items():
        remaining = credit_remaining(line)
        taken_back += remaining
        session.add(
            CreditEvent(
                tenant_id=tenant.id,
                customer_package_id=purchase.id,
                version_item_id=item_id,
                kind="voided",
                quantity=-remaining,
                actor_type="user",
                actor_id=actor_ref.id,
                actor_name=actor_ref.name,
                notes=payload.reason.strip(),
                occurred_at=now,
            )
        )
    await record_audit(
        session,
        tenant_id=tenant.id,
        entity_type="customer_package",
        entity_id=purchase.id,
        action="void",
        actor=actor_ref,
        changes={"creditsTakenBack": {"from": None, "to": taken_back}},
        notes=payload.reason.strip(),
    )
    await session.commit()
    session.expire_all()
    stored = await session.scalar(select(CustomerPackage).where(CustomerPackage.id == customer_package_id))
    return (await _customer_package_responses(session, [stored]))[0]
