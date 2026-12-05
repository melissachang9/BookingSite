from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.http import api_exception
from app.db.models import (
    FormDefinition,
    FormResponse,
    FormServiceExclusion,
    FormVersion,
    Service,
    ServiceCategory,
    ServiceCategoryFormAttachment,
    ServiceFormAttachment,
)
from app.schemas.forms import (
    CreateFormRequest,
    FormListResponse,
    FormSchemaPayload,
    FormSummaryResponse,
    UpdateFormRequest,
)
from app.services.tenants import get_tenant_by_slug


def _normalize_category(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = " ".join(value.strip().split())
    if not normalized:
        return None

    if normalized == normalized.lower():
        if re.fullmatch(r"[a-z]{1,5}", normalized):
            return normalized.upper()

        parts = re.split(r"([\s\-/&]+)", normalized)
        return "".join(part.capitalize() if not re.fullmatch(r"[\s\-/&]+", part) else part for part in parts)

    return normalized


async def list_tenant_forms(
    session: AsyncSession,
    tenant_slug: str,
) -> FormListResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    forms = (
        await session.scalars(
            select(FormDefinition)
            .options(selectinload(FormDefinition.service_attachments), selectinload(FormDefinition.category_attachments), selectinload(FormDefinition.service_exclusions))
            .where(FormDefinition.tenant_id == tenant.id)
            .order_by(FormDefinition.name.asc())
        )
    ).all()

    items: list[FormSummaryResponse] = []
    for form in forms:
        latest_version = await _get_latest_version(session, form.id)
        svc_ids = [att.service_id for att in form.service_attachments]
        category_ids = [att.category_id for att in form.category_attachments]
        items.append(
            _form_to_summary(
                form, latest_version, svc_ids, category_ids,
                [exclusion.service_id for exclusion in form.service_exclusions],
            )
        )

    return FormListResponse(items=items)


async def create_tenant_form(
    session: AsyncSession,
    tenant_slug: str,
    payload: CreateFormRequest,
) -> FormSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    form = FormDefinition(
        tenant_id=tenant.id,
        name=payload.name.strip(),
        category=_normalize_category(payload.category),
        scope=payload.scope,
        customer_prompt_timing=payload.customer_prompt_timing,
        review_required=payload.review_required,
        is_active=True,
    )
    session.add(form)
    await session.flush()

    version = FormVersion(
        tenant_id=tenant.id,
        form_id=form.id,
        version_number=1,
        schema_json=payload.schema.model_dump() if payload.schema else {},
    )
    session.add(version)
    await session.flush()

    # Attach to services
    category_ids = await _sync_category_attachments(session, tenant.id, form.id, payload.category_ids)

    # Required nowhere unless the request says so: "every service" must be asked for, never implied.
    if payload.applies_to_all_services:
        await _sync_service_attachments(
            session, tenant.id, form.id, version.id, [], form.customer_prompt_timing or "pre_booking", all_when_empty=True,
        )
        service_ids: list[str] = []
    else:
        await _sync_service_attachments(
            session, tenant.id, form.id, version.id, payload.service_ids,
            form.customer_prompt_timing or "pre_booking", all_when_empty=False,
        )
        service_ids = payload.service_ids

    await session.commit()
    return _form_to_summary(form, version, service_ids, category_ids, [])


async def update_tenant_form(
    session: AsyncSession,
    tenant_slug: str,
    form_id: str,
    payload: UpdateFormRequest,
) -> FormSummaryResponse:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    form = await session.scalar(
        select(FormDefinition).where(
            FormDefinition.tenant_id == tenant.id,
            FormDefinition.id == form_id,
        )
    )
    if form is None:
        raise api_exception(404, "not_found", "Form was not found for this tenant.")

    if payload.name is not None:
        form.name = payload.name.strip()
    if "category" in payload.model_fields_set:
        form.category = _normalize_category(payload.category)
    if payload.scope is not None:
        form.scope = payload.scope
    if payload.customer_prompt_timing is not None:
        form.customer_prompt_timing = payload.customer_prompt_timing
    if payload.review_required is not None:
        form.review_required = payload.review_required
    if payload.is_active is not None:
        form.is_active = payload.is_active

    latest_version = await _get_latest_version(session, form.id)

    if payload.schema is not None:
        new_version = FormVersion(
            tenant_id=tenant.id,
            form_id=form.id,
            version_number=(latest_version.version_number + 1) if latest_version else 1,
            schema_json=payload.schema.model_dump(),
        )
        session.add(new_version)
        await session.flush()
        latest_version = new_version

    # Sync service attachments
    category_ids: list[str] | None = None
    if payload.category_ids is not None:
        category_ids = await _sync_category_attachments(session, tenant.id, form.id, payload.category_ids)
    else:
        category_ids = [
            att.category_id
            for att in (
                await session.scalars(
                    select(ServiceCategoryFormAttachment).where(
                        ServiceCategoryFormAttachment.tenant_id == tenant.id,
                        ServiceCategoryFormAttachment.form_id == form.id,
                    )
                )
            ).all()
        ]

    service_ids: list[str] | None = None
    timing = form.customer_prompt_timing or "pre_booking"
    if latest_version is not None and payload.applies_to_all_services is True:
        await _sync_service_attachments(session, tenant.id, form.id, latest_version.id, [], timing, all_when_empty=True)
        service_ids = []
    elif latest_version is not None and (payload.applies_to_all_services is False or payload.service_ids is not None):
        # Choosing services turns "every service" off; an empty list on its own leaves the flag as it was.
        chosen = payload.service_ids if payload.service_ids is not None else []
        keep_all = payload.applies_to_all_services is None and not chosen and form.applies_to_all_services
        await _sync_service_attachments(
            session, tenant.id, form.id, latest_version.id, chosen, timing, all_when_empty=keep_all,
        )
        service_ids = chosen

    if payload.excluded_service_ids is not None:
        excluded = await _sync_service_exclusions(session, tenant.id, form.id, payload.excluded_service_ids)
    else:
        excluded = list(
            (
                await session.scalars(
                    select(FormServiceExclusion.service_id).where(
                        FormServiceExclusion.tenant_id == tenant.id,
                        FormServiceExclusion.form_id == form.id,
                    )
                )
            ).all()
        )

    await session.commit()
    return _form_to_summary(form, latest_version, service_ids, category_ids, excluded)


async def _get_latest_version(
    session: AsyncSession,
    form_id: str,
) -> FormVersion | None:
    return await session.scalar(
        select(FormVersion)
        .where(FormVersion.form_id == form_id)
        .order_by(FormVersion.version_number.desc())
        .limit(1)
    )


def _form_to_summary(
    form: FormDefinition,
    version: FormVersion | None,
    service_ids: list[str] | None = None,
    category_ids: list[str] | None = None,
    excluded_service_ids: list[str] | None = None,
) -> FormSummaryResponse:
    schema = None
    if version is not None and version.schema_json:
        try:
            schema = FormSchemaPayload(**version.schema_json)
        except Exception:
            schema = None

    return FormSummaryResponse(
        id=form.id,
        tenant_id=form.tenant_id,
        created_at=form.created_at,
        updated_at=form.updated_at,
        name=form.name,
        category=form.category,
        scope=form.scope,
        customer_prompt_timing=form.customer_prompt_timing,
        review_required=form.review_required,
        is_active=form.is_active,
        applies_to_all_services=form.applies_to_all_services,
        current_version_id=version.id if version else None,
        current_version_number=version.version_number if version else None,
        schema=schema,
        service_ids=service_ids if service_ids is not None else [],
        category_ids=category_ids if category_ids is not None else [],
        excluded_service_ids=excluded_service_ids if excluded_service_ids is not None else [],
    )


async def _sync_service_attachments(
    session: AsyncSession,
    tenant_id: str,
    form_id: str,
    version_id: str,
    service_ids: list[str],
    timing: str = "pre_booking",
    all_when_empty: bool = True,
) -> None:
    """Replace all service attachments for a form with the given service IDs.

    An empty list applies the form to every service, unless `all_when_empty` is off
    (the form is required through service categories instead).
    """
    # Delete existing attachments
    existing = (
        await session.scalars(
            select(ServiceFormAttachment).where(
                ServiceFormAttachment.tenant_id == tenant_id,
                ServiceFormAttachment.form_id == form_id,
            )
        )
    ).all()
    for att in existing:
        await session.delete(att)

    # Load the form to update its applies_to_all_services flag
    form = await session.scalar(
        select(FormDefinition).where(
            FormDefinition.tenant_id == tenant_id,
            FormDefinition.id == form_id,
        )
    )

    if not service_ids:
        if form is not None:
            form.applies_to_all_services = all_when_empty
        return

    if form is not None:
        form.applies_to_all_services = False

    # Create new attachments using the form's own timing
    for service_id in service_ids:
        att = ServiceFormAttachment(
            tenant_id=tenant_id,
            service_id=service_id,
            form_id=form_id,
            form_version_id=version_id,
            customer_prompt_timing=timing,
        )
        session.add(att)


async def _sync_service_exclusions(
    session: AsyncSession,
    tenant_id: str,
    form_id: str,
    service_ids: list[str],
) -> list[str]:
    """Replace the services that opt out of a form. Every service must belong to the tenant."""
    wanted = list(dict.fromkeys(service_ids))
    if wanted:
        found = set(
            (
                await session.scalars(
                    select(Service.id).where(Service.tenant_id == tenant_id, Service.id.in_(wanted))
                )
            ).all()
        )
        if found != set(wanted):
            raise api_exception(404, "not_found", "One or more services were not found for this tenant.")
    existing = (
        await session.scalars(
            select(FormServiceExclusion).where(
                FormServiceExclusion.tenant_id == tenant_id,
                FormServiceExclusion.form_id == form_id,
            )
        )
    ).all()
    keep: set[str] = set()
    for row in existing:
        if row.service_id in wanted:
            keep.add(row.service_id)
        else:
            await session.delete(row)
    for service_id in wanted:
        if service_id not in keep:
            session.add(FormServiceExclusion(tenant_id=tenant_id, form_id=form_id, service_id=service_id))
    return wanted


async def _sync_category_attachments(
    session: AsyncSession,
    tenant_id: str,
    form_id: str,
    category_ids: list[str],
) -> list[str]:
    """Replace the categories that require a form. Every category must belong to the tenant."""
    wanted = list(dict.fromkeys(category_ids))
    if wanted:
        found = set(
            (
                await session.scalars(
                    select(ServiceCategory.id).where(
                        ServiceCategory.tenant_id == tenant_id,
                        ServiceCategory.id.in_(wanted),
                    )
                )
            ).all()
        )
        if found != set(wanted):
            raise api_exception(404, "not_found", "One or more service categories were not found for this tenant.")
    existing = (
        await session.scalars(
            select(ServiceCategoryFormAttachment).where(
                ServiceCategoryFormAttachment.tenant_id == tenant_id,
                ServiceCategoryFormAttachment.form_id == form_id,
            )
        )
    ).all()
    keep = set()
    for attachment in existing:
        if attachment.category_id in wanted:
            keep.add(attachment.category_id)
        else:
            await session.delete(attachment)
    for category_id in wanted:
        if category_id not in keep:
            session.add(
                ServiceCategoryFormAttachment(tenant_id=tenant_id, category_id=category_id, form_id=form_id)
            )
    return wanted


async def delete_tenant_form(
    session: AsyncSession,
    tenant_slug: str,
    form_id: str,
) -> None:
    tenant = await get_tenant_by_slug(session, tenant_slug)
    form = await session.scalar(
        select(FormDefinition).where(
            FormDefinition.tenant_id == tenant.id,
            FormDefinition.id == form_id,
        )
    )
    if form is None:
        raise api_exception(404, "not_found", "Form was not found for this tenant.")

    has_responses = await session.scalar(
        select(FormResponse.id).where(FormResponse.tenant_id == tenant.id, FormResponse.form_id == form_id).limit(1)
    )
    if has_responses is not None:
        # Submitted responses are permanent records; keep the form they were answered against.
        raise api_exception(409, "conflict", "This form has submitted responses and cannot be deleted. Deactivate it instead.")

    # Delete service attachments first (FK constraint)
    attachments = await session.scalars(
        select(ServiceFormAttachment).where(
            ServiceFormAttachment.tenant_id == tenant.id,
            ServiceFormAttachment.form_id == form_id,
        )
    )
    for att in attachments:
        await session.delete(att)
    category_attachments = await session.scalars(
        select(ServiceCategoryFormAttachment).where(
            ServiceCategoryFormAttachment.tenant_id == tenant.id,
            ServiceCategoryFormAttachment.form_id == form_id,
        )
    )
    for att in category_attachments:
        await session.delete(att)

    # Delete all versions
    versions = await session.scalars(
        select(FormVersion).where(FormVersion.form_id == form_id)
    )
    for version in versions:
        await session.delete(version)

    await session.delete(form)
    await session.commit()
