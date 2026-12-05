from __future__ import annotations

from datetime import datetime
from typing import Literal, Any

from pydantic import Field

from app.schemas.base import CamelModel

# Customer forms are shown to clients; internal forms stay with staff. Timing applies to customer forms.
FormScope = Literal["customer", "internal"]
CustomerPromptTiming = Literal["pre_booking", "pre_visit", "post_visit"]


class FormFieldOptionSchema(CamelModel):
    label: str
    value: str
    help_text: str | None = None


class FormFieldSchema(CamelModel):
    id: str
    type: str
    label: str
    required: bool = False
    help_text: str | None = None
    placeholder: str | None = None
    options: list[FormFieldOptionSchema] = Field(default_factory=list)
    content: str | None = None


class FormSchemaPayload(CamelModel):
    title: str = ""
    description: str | None = None
    fields: list[FormFieldSchema] = Field(default_factory=list)


class FormSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    name: str
    category: str | None = None
    scope: str
    customer_prompt_timing: str | None = None
    review_required: bool = False
    is_active: bool
    applies_to_all_services: bool = False
    current_version_id: str | None = None
    current_version_number: int | None = None
    schema: FormSchemaPayload | None = None
    service_ids: list[str] = Field(default_factory=list)
    # Service categories whose services all require this form.
    category_ids: list[str] = Field(default_factory=list)
    # Services that opt out of this form even though "all services" or their category requires it.
    excluded_service_ids: list[str] = Field(default_factory=list)


class FormListResponse(CamelModel):
    items: list[FormSummaryResponse]


class CreateFormRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    category: str | None = Field(default=None, max_length=100)
    scope: FormScope = Field(default="customer")
    customer_prompt_timing: CustomerPromptTiming | None = None
    review_required: bool = False
    schema: FormSchemaPayload = Field(default_factory=FormSchemaPayload)
    # A new form is not required anywhere until this is set, or services or categories are chosen.
    applies_to_all_services: bool = False
    service_ids: list[str] = Field(default_factory=list)
    category_ids: list[str] = Field(default_factory=list)


class UpdateFormRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: str | None = Field(default=None, max_length=100)
    scope: FormScope | None = None
    customer_prompt_timing: CustomerPromptTiming | None = None
    review_required: bool | None = None
    is_active: bool | None = None
    schema: FormSchemaPayload | None = None
    # True requires the form for every service (any chosen services are ignored); False turns that off.
    applies_to_all_services: bool | None = None
    service_ids: list[str] | None = None
    category_ids: list[str] | None = None
    excluded_service_ids: list[str] | None = None


class FormRequirementResponse(CamelModel):
    id: str
    booking_id: str | None = None
    booking_draft_id: str | None = None
    form_id: str
    form_version_id: str
    scope: str
    customer_prompt_timing: str | None = None
    status: str
    satisfied_by_response_id: str | None = None
    form_title: str | None = None
    form_description: str | None = None
    schema: dict[str, Any] | None = None
    draft_answers: dict[str, Any] | None = None


class SubmitFormRequirementRequest(CamelModel):
    answers: dict[str, Any] = Field(default_factory=dict)


class FormResponseSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    form_id: str
    form_version_id: str
    customer_id: str
    booking_id: str | None = None
    booking_draft_id: str | None = None
    scope: str
    customer_prompt_timing: str | None = None
    submitted_at: datetime
    filled_by_user_id: str | None = None
    answers: dict[str, Any]
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class BookingFormResponseEntry(CamelModel):
    id: str
    form_id: str
    form_version_id: str
    form_name: str
    form_version_number: int
    scope: str
    customer_prompt_timing: str | None = None
    submitted_at: datetime
    answers: dict[str, Any]
    schema: dict[str, Any] | None = None
    attachments: list[dict[str, Any]] = Field(default_factory=list)


class BookingFormResponseListResponse(CamelModel):
    items: list[BookingFormResponseEntry] = Field(default_factory=list)


class BookingFormRequirementEntry(CamelModel):
    id: str
    form_id: str
    form_version_id: str
    form_name: str
    form_description: str | None = None
    scope: str
    customer_prompt_timing: str | None = None
    status: str
    satisfied_by_response_id: str | None = None
    schema: dict[str, Any] | None = None
    draft_answers: dict[str, Any] | None = None


class BookingFormRequirementListResponse(CamelModel):
    items: list[BookingFormRequirementEntry] = Field(default_factory=list)


class SendFormReminderResponse(CamelModel):
    booking_id: str
    pending_requirement_count: int
    recipient_email: str
    provider: str
    provider_message_id: str
    sent_at: datetime
    manage_url: str


class InternalFormOption(CamelModel):
    """An internal form staff can fill in for a client, at its current version."""

    id: str
    name: str
    description: str | None = None
    form_version_id: str
    version_number: int
    schema: dict[str, Any]


class InternalFormOptionListResponse(CamelModel):
    items: list[InternalFormOption] = Field(default_factory=list)


class SubmitInternalFormRequest(CamelModel):
    answers: dict[str, Any]
    # Optionally ties the note to a visit; it must belong to the same client.
    booking_id: str | None = None


class InternalFormResponseEntry(BookingFormResponseEntry):
    booking_id: str | None = None
    submitted_by_name: str | None = None


class InternalFormResponseListResponse(CamelModel):
    items: list[InternalFormResponseEntry] = Field(default_factory=list)
