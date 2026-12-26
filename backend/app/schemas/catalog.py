from __future__ import annotations

from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import re
from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator, model_validator

from app.schemas.base import CamelModel


class BookingScreeningOptionResponse(CamelModel):
    id: str
    label: str
    description: str | None = None


class BookingScreeningResponse(CamelModel):
    enabled: bool = False
    title: str = "How can we help?"
    options: list[BookingScreeningOptionResponse] = Field(default_factory=list)


class BookingAdResponse(CamelModel):
    enabled: bool = True
    # The small line above each panel's headline, e.g. "This season".
    label: str | None = None
    # Background of the first screen's marketing card, as a #RGB / #RRGGBB hex. Empty means the default.
    panel_color: str | None = None
    service_label: str | None = None
    location_label: str | None = None
    headline: str | None = None
    body: str | None = None
    image_url: str | None = None
    image_alt_text: str | None = None
    # Each screen can have its own photo; empty falls back to image_url.
    service_image_url: str | None = None
    service_image_alt_text: str | None = None
    location_image_url: str | None = None
    location_image_alt_text: str | None = None
    service_headline: str | None = None
    service_body: str | None = None
    location_headline: str | None = None
    location_body: str | None = None
    review_headline: str | None = None
    review_body: str | None = None


class FinancingResponse(CamelModel):
    """A studio-wide link to a financing option, shown beside each service price on the booking site."""

    enabled: bool = False
    # The button's label, e.g. "See financing options".
    button_text: str | None = None
    link_url: str | None = None
    # Instalments the monthly figure is spread over: each service shows its price divided by this.
    months: int | None = None
    # Optional wording the studio's financing provider requires or allows; shown only when filled in.
    apr_label: str | None = None  # e.g. "0% APR"
    disclosure: str | None = None  # e.g. "Subject to approval."
    terms_url: str | None = None


class ServiceFinancingResponse(CamelModel):
    """What one service shows for financing once the studio setting and the service's own choice are applied."""

    button_text: str
    link_url: str
    months: int
    monthly_cents: int
    apr_label: str | None = None
    disclosure: str | None = None
    terms_url: str | None = None


FINANCING_SERVICE_MODES = ("on", "off", "custom")
FINANCING_CATEGORY_MODES = ("on", "off")


def _validate_financing_url(value: str | None, field_name: str) -> None:
    if value is None or not value.strip():
        raise ValueError(f"{field_name} is required.")
    link = value.strip()
    if len(link) > 2048:
        raise ValueError(f"{field_name} must be 2048 characters or fewer.")
    if not re.match(r"^https?://[^\s]+$", link, re.IGNORECASE):
        raise ValueError(f"{field_name} must be a web address starting with http:// or https://.")


class TenantBrandingResponse(CamelModel):
    logo_url: str | None = None
    favicon_url: str | None = None
    homepage_url: str | None = None
    primary_color: str | None = None
    accent_color: str | None = None
    photos: list[str] = Field(default_factory=list)
    service_catalog_mode: str | None = None
    service_categories: list[str] = Field(default_factory=list)
    booking_screening: BookingScreeningResponse | None = None
    booking_ad: BookingAdResponse | None = None
    financing: FinancingResponse | None = None


_HEX_COLOR_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")


class UpdateTenantBrandingRequest(CamelModel):
    logo_url: str | None = Field(default=None, max_length=2048)
    favicon_url: str | None = Field(default=None, max_length=2048)
    primary_color: str | None = Field(default=None, max_length=16)
    accent_color: str | None = Field(default=None, max_length=16)
    photos: list[str] | None = Field(default=None, max_length=24)
    booking_ad: BookingAdResponse | None = None
    financing: FinancingResponse | None = None

    @model_validator(mode="after")
    def _validate(self) -> "UpdateTenantBrandingRequest":
        if self.financing is not None:
            if self.financing.button_text is not None and len(self.financing.button_text.strip()) > 60:
                raise ValueError("financing.button_text must be 60 characters or fewer.")
            if self.financing.apr_label is not None and len(self.financing.apr_label.strip()) > 24:
                raise ValueError("financing.apr_label must be 24 characters or fewer.")
            if self.financing.disclosure is not None and len(self.financing.disclosure.strip()) > 400:
                raise ValueError("financing.disclosure must be 400 characters or fewer.")
            if self.financing.terms_url is not None and self.financing.terms_url.strip():
                _validate_financing_url(self.financing.terms_url, "financing.terms_url")
            if self.financing.enabled:
                _validate_financing_url(self.financing.link_url, "financing.link_url")
                if self.financing.months is None or not 2 <= self.financing.months <= 84:
                    raise ValueError("financing.months must be from 2 to 84.")
        for field_name, value in (("primary_color", self.primary_color), ("accent_color", self.accent_color)):
            if value is not None and value.strip() and not _HEX_COLOR_RE.match(value.strip()):
                raise ValueError(f"{field_name} must be a #RGB or #RRGGBB hex color.")
        if self.photos is not None:
            for url in self.photos:
                if not isinstance(url, str) or not url.strip():
                    raise ValueError("photos entries must be non-empty URLs.")
                if len(url) > 2048:
                    raise ValueError("photos entries must be 2048 characters or fewer.")
        if self.booking_ad is not None:
            panel_color = self.booking_ad.panel_color
            if panel_color is not None and panel_color.strip() and not _HEX_COLOR_RE.match(panel_color.strip()):
                raise ValueError("booking_ad.panel_color must be a #RGB or #RRGGBB hex color.")
            for value in (self.booking_ad.image_url, self.booking_ad.service_image_url, self.booking_ad.location_image_url):
                if value is not None and len(value) > 2048:
                    raise ValueError("booking_ad.image_url must be 2048 characters or fewer.")
            for value in (self.booking_ad.label, self.booking_ad.service_label, self.booking_ad.location_label, self.booking_ad.headline, self.booking_ad.body, self.booking_ad.image_alt_text, self.booking_ad.service_image_alt_text, self.booking_ad.location_image_alt_text, self.booking_ad.service_headline, self.booking_ad.service_body, self.booking_ad.location_headline, self.booking_ad.location_body, self.booking_ad.review_headline, self.booking_ad.review_body):
                if value is not None and len(value) > 512:
                    raise ValueError("booking_ad text fields must be 512 characters or fewer.")
        return self


class BusinessHoursDayResponse(CamelModel):
    open: str = "09:00"
    close: str = "17:00"
    closed: bool = False


class BusinessHoursWeekResponse(CamelModel):
    mon: BusinessHoursDayResponse = Field(default_factory=BusinessHoursDayResponse)
    tue: BusinessHoursDayResponse = Field(default_factory=BusinessHoursDayResponse)
    wed: BusinessHoursDayResponse = Field(default_factory=BusinessHoursDayResponse)
    thu: BusinessHoursDayResponse = Field(default_factory=BusinessHoursDayResponse)
    fri: BusinessHoursDayResponse = Field(default_factory=BusinessHoursDayResponse)
    sat: BusinessHoursDayResponse = Field(default_factory=lambda: BusinessHoursDayResponse(closed=True))
    sun: BusinessHoursDayResponse = Field(default_factory=lambda: BusinessHoursDayResponse(closed=True))


class CustomEmailSettingsResponse(CamelModel):
    from_address: str | None = None
    domain: str | None = None
    verified: bool = False


class TenantSettingsResponse(CamelModel):
    cancellation_window_hours: int
    refund_inside_window: bool
    cancellation_refund_method: Literal["original_payment", "wallet_credit"] = "original_payment"
    reminder_hours_before: int
    min_lead_time_minutes: int
    max_advance_booking_days: int
    no_show_fee_cents: int
    auto_charge_no_show_fee: bool | None = None
    calendar_display_start_hour: int = 9
    calendar_display_end_hour: int = 19
    week_starts_on: int = 0  # 0=Sunday, 1=Monday, ..., 6=Saturday
    country: str = "US"
    currency: str = "USD"
    payment_link_expiry_minutes: int = 30
    # Public ad-tracking IDs the booking pages load; null = that ad platform is not used.
    meta_pixel_id: str | None = None
    google_tag_id: str | None = None
    # Label of the Google Ads "booking" conversion (the part after the slash in AW-123/abc).
    google_conversion_label: str | None = None
    # Set only by connecting/disconnecting a processor, never by the settings PATCH.
    payment_processor: str | None = None
    sms_phone: str | None = None
    business_hours_enabled: bool = False
    restrict_providers_to_business_hours: bool = False
    business_hours: BusinessHoursWeekResponse = Field(default_factory=BusinessHoursWeekResponse)
    client_ownership_enabled: bool = False
    online_booking_owner_assignment_enabled: bool = False
    custom_email: CustomEmailSettingsResponse = Field(default_factory=CustomEmailSettingsResponse)
    wallet_enabled: bool = False
    wallet_expiration_months: int | None = None
    membership_enabled: bool = False
    credit_no_show_handling: Literal["credit_used", "fee", "both"] = "credit_used"
    membership_rollover_cycles: int = 0
    membership_rollover_cap: int | None = None
    credit_sharing: Literal["off", "named_people", "transfer"] = "off"
    custom_payment_methods: list["CustomPaymentMethodResponse"] = Field(default_factory=list)


class CustomPaymentMethodResponse(CamelModel):
    id: str
    label: str


class CustomPaymentMethodRequest(CamelModel):
    id: str = Field(min_length=1, max_length=64)
    label: str = Field(min_length=1, max_length=128)


_HHMM_RE = re.compile(r"^(?:[01]\d|2[0-3]):[0-5]\d$")


class BusinessHoursDayRequest(CamelModel):
    open: str = "09:00"
    close: str = "17:00"
    closed: bool = False

    @model_validator(mode="after")
    def _validate_window(self) -> "BusinessHoursDayRequest":
        if not _HHMM_RE.match(self.open):
            raise ValueError("open must be HH:MM 24-hour format.")
        if not _HHMM_RE.match(self.close):
            raise ValueError("close must be HH:MM 24-hour format.")
        if not self.closed and self.open >= self.close:
            raise ValueError("open must be earlier than close on open days.")
        return self


class BusinessHoursWeekRequest(CamelModel):
    mon: BusinessHoursDayRequest = Field(default_factory=BusinessHoursDayRequest)
    tue: BusinessHoursDayRequest = Field(default_factory=BusinessHoursDayRequest)
    wed: BusinessHoursDayRequest = Field(default_factory=BusinessHoursDayRequest)
    thu: BusinessHoursDayRequest = Field(default_factory=BusinessHoursDayRequest)
    fri: BusinessHoursDayRequest = Field(default_factory=BusinessHoursDayRequest)
    sat: BusinessHoursDayRequest = Field(default_factory=lambda: BusinessHoursDayRequest(closed=True))
    sun: BusinessHoursDayRequest = Field(default_factory=lambda: BusinessHoursDayRequest(closed=True))


class UpdateTenantBusinessHoursRequest(CamelModel):
    business_hours_enabled: bool | None = None
    restrict_providers_to_business_hours: bool | None = None
    business_hours: BusinessHoursWeekRequest | None = None


class UpdateTenantClientOwnershipRequest(CamelModel):
    client_ownership_enabled: bool | None = None
    online_booking_owner_assignment_enabled: bool | None = None


class UpdateTenantWalletMembershipRequest(CamelModel):
    wallet_enabled: bool | None = None
    wallet_expiration_months: int | None = None
    membership_enabled: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> "UpdateTenantWalletMembershipRequest":
        if self.wallet_expiration_months is not None and self.wallet_expiration_months <= 0:
            raise ValueError("walletExpirationMonths must be a positive integer.")
        return self


class UpdateTenantCreditSettingsRequest(CamelModel):
    """Business-wide rules for prepaid credits. Omitted fields are left as they are."""

    credit_no_show_handling: Literal["credit_used", "fee", "both"] | None = None
    # 0 turns rollover off; otherwise unused membership credits carry for this many billing cycles.
    membership_rollover_cycles: int | None = Field(default=None, ge=0, le=24)
    # null = no cap on rolled-over credits.
    membership_rollover_cap: int | None = Field(default=None, ge=1, le=1000)
    credit_sharing: Literal["off", "named_people", "transfer"] | None = None

    @model_validator(mode="after")
    def _no_nulls_for_required_choices(self) -> "UpdateTenantCreditSettingsRequest":
        for field in ("credit_no_show_handling", "membership_rollover_cycles", "credit_sharing"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        return self


class UpdateTenantCustomEmailRequest(CamelModel):
    from_address: str | None = None
    domain: str | None = None

    @model_validator(mode="after")
    def _validate(self) -> "UpdateTenantCustomEmailRequest":
        if self.from_address is not None and self.from_address.strip():
            if "@" not in self.from_address or self.from_address.strip() != self.from_address:
                raise ValueError("fromAddress must be a valid email address.")
        if self.domain is not None and self.domain.strip():
            if " " in self.domain or "." not in self.domain:
                raise ValueError("domain must be a valid host name.")
        return self


class EmailDnsRecordResponse(CamelModel):
    type: str
    host: str
    value: str


class EmailDnsResponse(CamelModel):
    domain: str | None = None
    records: list[EmailDnsRecordResponse] = Field(default_factory=list)
    verified: bool = False


class UpdateTenantSettingsRequest(CamelModel):
    calendar_display_start_hour: int | None = Field(default=None, ge=0, le=23)
    calendar_display_end_hour: int | None = Field(default=None, ge=1, le=24)
    week_starts_on: int | None = Field(default=None, ge=0, le=6)
    reminder_hours_before: int | None = Field(default=None, ge=1, le=168)
    appointment_reminder_hours: int | None = Field(default=None, ge=1, le=168)
    appointment_reminder_channels: list[str] | None = None
    cancellation_window_hours: int | None = Field(default=None, ge=0, le=168)
    refund_inside_window: bool | None = None
    cancellation_refund_method: Literal["original_payment", "wallet_credit"] | None = None
    min_lead_time_minutes: int | None = Field(default=None, ge=0, le=1440)
    max_advance_booking_days: int | None = Field(default=None, ge=1, le=365)
    no_show_fee_cents: int | None = Field(default=None, ge=0, le=100000)
    auto_charge_no_show_fee: bool | None = None
    payment_link_expiry_minutes: int | None = Field(default=None, ge=30, le=1440)
    custom_payment_methods: list[CustomPaymentMethodRequest] | None = None
    # Meta Pixel ID (digits) and Google tag ID (G-, AW- or GT- prefix). An empty string turns that platform off.
    meta_pixel_id: str | None = Field(default=None, pattern=r"^(\d{5,20})?$")
    google_tag_id: str | None = Field(default=None, pattern=r"^((G|AW|GT)-[A-Z0-9]{4,20})?$")
    google_conversion_label: str | None = Field(default=None, pattern=r"^([A-Za-z0-9_-]{6,40})?$")

    @field_validator("meta_pixel_id", "google_tag_id", mode="before")
    @classmethod
    def _clean_tracking_id(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("google_conversion_label", mode="before")
    @classmethod
    def _clean_conversion_label(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


SUPPORTED_CURRENCIES = ("USD", "CAD", "EUR", "GBP", "AUD", "MXN")


class UpdateTenantBusinessRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    homepage_url: str | None = Field(default=None, max_length=255)
    country: str | None = Field(default=None, min_length=2, max_length=3, pattern=r"^[A-Za-z]{2,3}$")
    currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    sms_phone: str | None = Field(default=None, max_length=32)
    # IANA name such as "America/Vancouver". Appointment times are stored exactly; this decides
    # how they are shown and how weekly hours and business hours are read.
    timezone: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def _validate(self) -> "UpdateTenantBusinessRequest":
        if self.timezone is not None:
            try:
                ZoneInfo(self.timezone.strip())
            except (ZoneInfoNotFoundError, ValueError, OSError):
                raise ValueError("timezone must be a valid IANA timezone, such as America/Vancouver.")
        if self.currency is not None and self.currency.upper() not in SUPPORTED_CURRENCIES:
            raise ValueError(
                f"Unsupported currency. Supported: {', '.join(SUPPORTED_CURRENCIES)}."
            )
        if self.sms_phone is not None and self.sms_phone.strip():
            stripped = self.sms_phone.strip()
            digits = sum(ch.isdigit() for ch in stripped)
            if digits < 7 or any(ch not in "+0123456789-() .x" for ch in stripped):
                raise ValueError("smsPhone must contain at least 7 digits and only standard phone characters.")
        return self


class TenantSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    slug: str
    name: str
    timezone: str
    default_location_id: str | None = None
    branding: TenantBrandingResponse
    settings: TenantSettingsResponse


class CreateTenantRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str = Field(min_length=3, max_length=255, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
    timezone: str = Field(min_length=3, max_length=100)
    location_name: str = Field(min_length=1, max_length=255)
    owner_name: str = Field(min_length=1, max_length=255)
    owner_email: str = Field(min_length=5, max_length=255)
    owner_password: str = Field(min_length=8, max_length=128)
    homepage_url: str | None = Field(default=None, max_length=255)
    primary_color: str | None = Field(default=None, max_length=32)
    accent_color: str | None = Field(default=None, max_length=32)
    # Cancellation policy, chosen at setup. Omitted fields keep the platform defaults.
    cancellation_window_hours: int | None = Field(default=None, ge=0, le=168)
    cancellation_refund_method: Literal["original_payment", "wallet_credit"] | None = None


class CreateTenantResponse(CamelModel):
    tenant: TenantSummaryResponse
    owner_email: str
    location_id: str


class LocationSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    name: str
    time_zone: str
    is_active: bool
    address_line1: str | None = None
    address_line2: str | None = None
    city: str | None = None
    state: str | None = None
    postal_code: str | None = None
    phone: str | None = None
    # Tax charged at this location, as a percent.
    service_tax_rate_percent: float = 0
    product_tax_rate_percent: float = 0


class CreateLocationRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    time_zone: str = Field(min_length=3, max_length=100)
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=40)
    service_tax_rate_percent: float = Field(default=0, ge=0, le=100)
    product_tax_rate_percent: float = Field(default=0, ge=0, le=100)

    @model_validator(mode="after")
    def _validate(self) -> "CreateLocationRequest":
        if self.phone is not None and self.phone.strip():
            stripped = self.phone.strip()
            digits = sum(ch.isdigit() for ch in stripped)
            if digits < 7 or any(ch not in "+0123456789-() .x" for ch in stripped):
                raise ValueError("phone must contain at least 7 digits and only standard phone characters.")
        return self


class UpdateLocationRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    time_zone: str | None = Field(default=None, min_length=3, max_length=100)
    address_line1: str | None = Field(default=None, max_length=255)
    address_line2: str | None = Field(default=None, max_length=255)
    city: str | None = Field(default=None, max_length=120)
    state: str | None = Field(default=None, max_length=120)
    postal_code: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=40)
    service_tax_rate_percent: float | None = Field(default=None, ge=0, le=100)
    product_tax_rate_percent: float | None = Field(default=None, ge=0, le=100)
    is_active: bool | None = None

    @model_validator(mode="after")
    def _validate(self) -> "UpdateLocationRequest":
        if self.phone is not None and self.phone.strip():
            stripped = self.phone.strip()
            digits = sum(ch.isdigit() for ch in stripped)
            if digits < 7 or any(ch not in "+0123456789-() .x" for ch in stripped):
                raise ValueError("phone must contain at least 7 digits and only standard phone characters.")
        return self


class ValueStackItem(CamelModel):
    label: str = Field(min_length=1, max_length=255)
    est_value_cents: int | None = Field(default=None, ge=0, le=10_000_000)


class SocialProof(CamelModel):
    quote: str = Field(min_length=1, max_length=2000)
    author: str | None = Field(default=None, max_length=255)
    image_url: str | None = Field(default=None, max_length=2048)


class CategoryFaqItem(CamelModel):
    question: str = Field(min_length=1, max_length=500)
    answer: str = Field(min_length=1, max_length=4000)


FEATURED_LABELS = ("signature", "most_popular", "new", "limited")


class ServiceSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    name: str
    description: str | None = None
    duration_minutes: int
    setup_buffer_minutes: int = 0
    cleanup_buffer_minutes: int = 0
    price_cents: int
    deposit_cents: int
    # What one visit costs to deliver; null when not entered.
    cost_cents: int | None = None
    is_active: bool
    image_url: str | None = None
    image_alt_text: str | None = None
    location_ids: list[str]
    form_ids: list[str]
    category_id: str | None = None
    sort_order: int = 0
    slug: str | None = None
    outcome_headline: str | None = None
    subheadline: str | None = None
    compare_at_price_cents: int | None = None
    featured_label: str | None = None
    value_stack: list[ValueStackItem] = Field(default_factory=list)
    bonuses: list[ValueStackItem] = Field(default_factory=list)
    guarantee_text: str | None = None
    social_proof: SocialProof | None = None
    scarcity_hint: str | None = None
    before_image_url: str | None = None
    before_image_alt: str | None = None
    after_image_url: str | None = None
    after_image_alt: str | None = None
    meta_description: str | None = None
    online_booking_description: str | None = None
    # The service's own online booking rules. None means "inherit from the category".
    require_card_on_file: bool | None = None
    booking_payment_mode: str | None = None
    booking_payment_value_cents: int | None = None
    booking_payment_percent: int | None = None
    provider_selection_mode: str | None = None  # client_choice, auto_assign, hide
    # What actually applies after inheritance, and where it comes from.
    effective_booking_payment_mode: str | None = None
    effective_booking_payment_value_cents: int | None = None
    effective_booking_payment_percent: int | None = None
    effective_booking_payment_source: str = "none"  # service | category | legacy | none
    effective_require_card_on_file: bool = False
    effective_require_card_source: str = "default"  # service | category | default
    effective_provider_selection_mode: str = "client_choice"
    effective_provider_selection_source: str = "default"
    # Whether the business tax rate applies. None on the service means "inherit from the category".
    is_taxable: bool | None = None
    effective_is_taxable: bool = True
    effective_tax_source: str = "default"  # service | category | default
    # Financing: None follows the category, "on" shows it, "off" hides it, "custom" shows it with its own link.
    financing_mode: str | None = None
    financing_url: str | None = None
    effective_financing: ServiceFinancingResponse | None = None


def _validate_provider_selection(mode: str | None) -> None:
    if mode and mode not in ("client_choice", "auto_assign", "hide"):
        raise ValueError("providerSelectionMode must be one of: client_choice, auto_assign, hide.")


def _validate_booking_payment(mode: str | None, percent: int | None) -> None:
    if mode is None or mode == "":
        return
    if mode not in ("none", "full", "partial_flat", "partial_percent"):
        raise ValueError("bookingPaymentMode must be one of: none, full, partial_flat, partial_percent.")
    if mode == "partial_percent" and percent is None:
        raise ValueError("bookingPaymentPercent is required for a percentage payment.")


class CreateServiceRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    duration_minutes: int = Field(ge=15, le=480)
    setup_buffer_minutes: int = Field(default=0, ge=0, le=120)
    cleanup_buffer_minutes: int = Field(default=0, ge=0, le=120)
    price_cents: int = Field(ge=0, le=500_000)
    deposit_cents: int = Field(ge=0, le=500_000)
    location_ids: list[str] = Field(min_length=1)
    is_active: bool = True
    category_id: str | None = None
    slug: str | None = Field(default=None, max_length=255)
    online_booking_description: str | None = Field(default=None, max_length=2000)
    require_card_on_file: bool | None = None
    is_taxable: bool | None = None
    booking_payment_mode: str | None = Field(default=None, max_length=32)
    booking_payment_value_cents: int | None = Field(default=None, ge=0, le=500_000)
    booking_payment_percent: int | None = Field(default=None, ge=0, le=100)
    provider_selection_mode: str | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def validate_deposit(self) -> "CreateServiceRequest":
        if self.deposit_cents > self.price_cents:
            raise ValueError("Deposit cannot exceed the service price.")
        _validate_booking_payment(self.booking_payment_mode, self.booking_payment_percent)
        _validate_provider_selection(self.provider_selection_mode)
        return self


class UpdateServiceRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    duration_minutes: int | None = Field(default=None, ge=15, le=480)
    setup_buffer_minutes: int | None = Field(default=None, ge=0, le=120)
    cleanup_buffer_minutes: int | None = Field(default=None, ge=0, le=120)
    price_cents: int | None = Field(default=None, ge=0, le=500_000)
    deposit_cents: int | None = Field(default=None, ge=0, le=500_000)
    cost_cents: int | None = Field(default=None, ge=0, le=500_000)
    clear_cost: bool = False
    location_ids: list[str] | None = None
    is_active: bool | None = None
    category_id: str | None = None
    clear_category: bool = False
    clear_description: bool = False
    slug: str | None = Field(default=None, max_length=255)
    outcome_headline: str | None = Field(default=None, max_length=255)
    subheadline: str | None = Field(default=None, max_length=4000)
    compare_at_price_cents: int | None = Field(default=None, ge=0, le=500_000)
    featured_label: str | None = Field(default=None, max_length=32)
    value_stack: list[ValueStackItem] | None = Field(default=None, max_length=12)
    bonuses: list[ValueStackItem] | None = Field(default=None, max_length=12)
    guarantee_text: str | None = Field(default=None, max_length=2000)
    social_proof: SocialProof | None = None
    scarcity_hint: str | None = Field(default=None, max_length=255)
    image_url: str | None = Field(default=None, max_length=2048)
    image_alt_text: str | None = Field(default=None, max_length=255)
    before_image_url: str | None = Field(default=None, max_length=2048)
    before_image_alt: str | None = Field(default=None, max_length=255)
    after_image_url: str | None = Field(default=None, max_length=2048)
    after_image_alt: str | None = Field(default=None, max_length=255)
    meta_description: str | None = Field(default=None, max_length=320)
    clear_slug: bool = False
    online_booking_description: str | None = Field(default=None, max_length=2000)
    clear_online_booking_description: bool = False
    require_card_on_file: bool | None = None
    booking_payment_mode: str | None = Field(default=None, max_length=32)
    booking_payment_value_cents: int | None = Field(default=None, ge=0, le=500_000)
    booking_payment_percent: int | None = Field(default=None, ge=0, le=100)
    provider_selection_mode: str | None = Field(default=None, max_length=32)
    clear_booking_payment_value: bool = False
    # Back to "inherit from the category" for each online booking rule.
    inherit_booking_payment: bool = False
    inherit_require_card_on_file: bool = False
    financing_mode: str | None = Field(default=None, max_length=16)
    financing_url: str | None = Field(default=None, max_length=2048)
    # Back to following the category's financing setting.
    inherit_financing: bool = False
    is_taxable: bool | None = None
    inherit_is_taxable: bool = False
    clear_outcome_headline: bool = False
    clear_subheadline: bool = False
    clear_compare_at_price: bool = False
    clear_featured_label: bool = False
    clear_guarantee_text: bool = False
    clear_social_proof: bool = False
    clear_scarcity_hint: bool = False
    clear_image: bool = False
    clear_before_image: bool = False
    clear_after_image: bool = False
    clear_meta_description: bool = False

    @model_validator(mode="after")
    def _validate(self) -> "UpdateServiceRequest":
        _validate_booking_payment(self.booking_payment_mode, self.booking_payment_percent)
        if self.financing_mode is not None:
            if self.financing_mode not in FINANCING_SERVICE_MODES:
                raise ValueError(f"financingMode must be one of: {', '.join(FINANCING_SERVICE_MODES)}.")
            if self.financing_mode == "custom":
                _validate_financing_url(self.financing_url, "financingUrl")
        _validate_provider_selection(self.provider_selection_mode)
        if (
            self.featured_label is not None
            and self.featured_label.strip()
            and self.featured_label.strip() not in FEATURED_LABELS
        ):
            raise ValueError(
                f"featuredLabel must be one of: {', '.join(FEATURED_LABELS)}."
            )
        if (
            self.compare_at_price_cents is not None
            and self.price_cents is not None
            and self.compare_at_price_cents <= self.price_cents
        ):
            raise ValueError(
                "compareAtPriceCents must be greater than priceCents to act as an anchor."
            )
        return self


class ServiceCategorySummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    name: str
    sort_order: int
    is_active: bool
    slug: str | None = None
    outcome_headline: str | None = None
    subheadline: str | None = None
    hero_image_url: str | None = None
    hero_image_alt: str | None = None
    value_stack: list[ValueStackItem] = Field(default_factory=list)
    bonuses: list[ValueStackItem] = Field(default_factory=list)
    guarantee_text: str | None = None
    social_proof: SocialProof | None = None
    scarcity_hint: str | None = None
    featured_label: str | None = None
    meta_description: str | None = None
    faqs: list[CategoryFaqItem] = Field(default_factory=list)
    # None = taxable. False stops the business tax rate applying to services that don't say otherwise.
    is_taxable: bool | None = None
    # Online booking rules inherited by every service that doesn't set its own. None = not set.
    booking_payment_mode: str | None = None
    booking_payment_value_cents: int | None = None
    booking_payment_percent: int | None = None
    require_card_on_file: bool | None = None
    provider_selection_mode: str | None = None
    # Whether the category's services show the studio's financing link ("on"/"off"); None = off.
    financing_mode: str | None = None
    form_ids: list[str] = Field(default_factory=list)


class ServiceCategoryListResponse(CamelModel):
    categories: list[ServiceCategorySummaryResponse]


class CreateServiceCategoryRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    slug: str | None = Field(default=None, max_length=255)


class UpdateServiceCategoryRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    is_active: bool | None = None
    slug: str | None = Field(default=None, max_length=255)
    outcome_headline: str | None = Field(default=None, max_length=255)
    subheadline: str | None = Field(default=None, max_length=4000)
    hero_image_url: str | None = Field(default=None, max_length=2048)
    hero_image_alt: str | None = Field(default=None, max_length=255)
    value_stack: list[ValueStackItem] | None = Field(default=None, max_length=12)
    bonuses: list[ValueStackItem] | None = Field(default=None, max_length=12)
    guarantee_text: str | None = Field(default=None, max_length=2000)
    social_proof: SocialProof | None = None
    scarcity_hint: str | None = Field(default=None, max_length=255)
    featured_label: str | None = Field(default=None, max_length=32)
    meta_description: str | None = Field(default=None, max_length=320)
    faqs: list[CategoryFaqItem] | None = Field(default=None, max_length=20)
    booking_payment_mode: str | None = Field(default=None, max_length=32)
    booking_payment_value_cents: int | None = Field(default=None, ge=0, le=500_000)
    booking_payment_percent: int | None = Field(default=None, ge=0, le=100)
    require_card_on_file: bool | None = None
    provider_selection_mode: str | None = Field(default=None, max_length=32)
    # Clears the category's rule so its services fall back to their own / no deposit.
    clear_booking_payment: bool = False
    is_taxable: bool | None = None
    clear_is_taxable: bool = False
    clear_require_card_on_file: bool = False
    clear_provider_selection_mode: bool = False
    financing_mode: str | None = Field(default=None, max_length=16)
    clear_financing: bool = False

    @model_validator(mode="after")
    def _validate_online_booking(self) -> "UpdateServiceCategoryRequest":
        _validate_booking_payment(self.booking_payment_mode, self.booking_payment_percent)
        _validate_provider_selection(self.provider_selection_mode)
        if self.financing_mode is not None and self.financing_mode not in FINANCING_CATEGORY_MODES:
            raise ValueError(f"financingMode must be one of: {', '.join(FINANCING_CATEGORY_MODES)}.")
        if self.booking_payment_mode == "partial_flat" and self.booking_payment_value_cents is None:
            raise ValueError("bookingPaymentValueCents is required for a fixed payment.")
        return self
    clear_slug: bool = False
    clear_outcome_headline: bool = False
    clear_subheadline: bool = False
    clear_hero_image: bool = False
    clear_guarantee_text: bool = False
    clear_social_proof: bool = False
    clear_scarcity_hint: bool = False
    clear_featured_label: bool = False
    clear_meta_description: bool = False

    @model_validator(mode="after")
    def _validate(self) -> "UpdateServiceCategoryRequest":
        if self.featured_label is not None and self.featured_label.strip():
            if self.featured_label.strip() not in FEATURED_LABELS:
                raise ValueError(
                    f"featuredLabel must be one of: {', '.join(FEATURED_LABELS)}."
                )
        return self


class PublicCategoryResponse(CamelModel):
    category: ServiceCategorySummaryResponse
    services: list[ServiceSummaryResponse]


class PublicServiceResponse(CamelModel):
    service: ServiceSummaryResponse
    category: ServiceCategorySummaryResponse | None = None


class ReorderRequest(CamelModel):
    ordered_ids: list[str] = Field(min_length=0)


class ProviderServiceVariantEntry(CamelModel):
    provider_id: str
    price_cents: int | None = Field(default=None, ge=0, le=500_000)
    duration_minutes: int | None = Field(default=None, ge=15, le=480)
    deposit_cents: int | None = Field(default=None, ge=0, le=500_000)
    commission_flat_cents: int | None = Field(default=None, ge=0, le=500_000)
    commission_basis_points: int | None = Field(default=None, ge=0, le=10_000)


class ProviderServiceVariantWithService(CamelModel):
    service_id: str
    price_cents: int | None = Field(default=None, ge=0, le=500_000)
    duration_minutes: int | None = Field(default=None, ge=15, le=480)
    deposit_cents: int | None = Field(default=None, ge=0, le=500_000)
    commission_flat_cents: int | None = Field(default=None, ge=0, le=500_000)
    commission_basis_points: int | None = Field(default=None, ge=0, le=10_000)


class ProviderServiceVariantListResponse(CamelModel):
    service_id: str
    variants: list[ProviderServiceVariantEntry]


class ProviderServiceVariantWithServiceListResponse(CamelModel):
    provider_id: str
    variants: list[ProviderServiceVariantWithService]


class ReplaceProviderServiceVariantsRequest(CamelModel):
    variants: list[ProviderServiceVariantEntry]


class ReplaceProviderServiceVariantsWithServiceRequest(CamelModel):
    variants: list[ProviderServiceVariantWithService]


class ServiceResourceEntry(CamelModel):
    resource_id: str
    quantity: int = Field(default=1, ge=1, le=100)


class ServiceResourceListResponse(CamelModel):
    service_id: str
    resources: list[ServiceResourceEntry]


class ReplaceServiceResourcesRequest(CamelModel):
    resources: list[ServiceResourceEntry]


class ProviderSummaryResponse(CamelModel):
    id: str
    tenant_id: str
    created_at: datetime
    updated_at: datetime
    user_id: str | None = None
    name: str
    email: str | None = None
    description: str | None = None
    image_url: str | None = None
    image_alt_text: str | None = None
    availability_label: str | None = None
    is_active: bool
    is_bookable_online: bool = True
    booking_slug: str | None = None
    booking_url: str | None = None
    service_ids: list[str]
    location_ids: list[str]
    # Per-service location offering: serviceId -> [locationId]. A service absent
    # from this map is offered at all of the provider's locations.
    service_locations: dict[str, list[str]] = Field(default_factory=dict)
    compensation_mode: str | None = None
    compensation_service_percent_bp: int | None = None
    compensation_product_percent_bp: int | None = None
    compensation_product_flat_cents: int | None = None
    compensation_hourly_cents: int | None = None
    compensation_flat_cents: int | None = None
    compensation_sliding_scale: list[dict] | None = None


class SlidingScaleTier(CamelModel):
    up_to_amount_cents: int = Field(ge=0, le=10_000_000)
    percent_bp: int = Field(ge=0, le=10_000)


class UpdateProviderCompensationRequest(CamelModel):
    compensation_mode: str | None = None  # "service_percent" | "sliding_scale" | "flat_per_booking" | "hourly" | None
    compensation_service_percent_bp: int | None = Field(default=None, ge=0, le=10_000)
    compensation_product_percent_bp: int | None = Field(default=None, ge=0, le=10_000)
    compensation_product_flat_cents: int | None = Field(default=None, ge=0, le=500_000)
    compensation_hourly_cents: int | None = Field(default=None, ge=0, le=100_000)
    compensation_flat_cents: int | None = Field(default=None, ge=0, le=500_000)
    compensation_sliding_scale: list[SlidingScaleTier] | None = None


class ProviderEarningsSummaryResponse(CamelModel):
    month_label: str
    treatment_revenue_cents: int = 0
    retail_revenue_cents: int = 0
    override_bookings_count: int = 0
    service_payout_cents: int = 0
    product_payout_cents: int = 0
    total_payout_cents: int = 0


class ServiceListResponse(CamelModel):
    services: list[ServiceSummaryResponse]


class ProviderListResponse(CamelModel):
    providers: list[ProviderSummaryResponse]


class LocationListResponse(CamelModel):
    locations: list[LocationSummaryResponse]


class TenantUserSummaryResponse(CamelModel):
    id: str
    email: str
    name: str
    role: str
    is_active: bool
    created_at: datetime
    phone: str | None = None
    avatar_url: str | None = None
    # Only set when the person was just created without a password: whether their invitation email went out.
    invite_sent: bool | None = None


class TenantUserListResponse(CamelModel):
    users: list[TenantUserSummaryResponse]


VALID_USER_ROLES = ("owner", "manager", "staff", "provider")

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _validate_role(value: str, *, field: str = "role") -> str:
    lowered = value.strip().lower()
    if lowered not in VALID_USER_ROLES:
        raise ValueError(f"{field} must be one of {', '.join(VALID_USER_ROLES)}.")
    return lowered


def _validate_email(value: str) -> str:
    stripped = value.strip()
    if not _EMAIL_RE.match(stripped):
        raise ValueError("email must be a valid email address.")
    return stripped.lower()


def _validate_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("password must be at least 8 characters long.")
    return value


def _normalize_optional(value: str | None) -> str | None:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


class CreateTenantUserRequest(CamelModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=32)
    # Left out, the person is emailed an invitation to choose their own password.
    initial_password: str | None = Field(default=None, min_length=8, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _validate(self) -> "CreateTenantUserRequest":
        self.email = _validate_email(self.email)
        self.role = _validate_role(self.role)
        self.initial_password = _validate_password(self.initial_password) if self.initial_password else None
        self.phone = _normalize_optional(self.phone)
        self.avatar_url = _normalize_optional(self.avatar_url)
        return self


class UpdateTenantUserRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    role: str | None = Field(default=None, min_length=1, max_length=32)
    is_active: bool | None = None
    phone: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def _validate(self) -> "UpdateTenantUserRequest":
        if self.role is not None:
            self.role = _validate_role(self.role)
        return self


class ResetTenantUserPasswordRequest(CamelModel):
    new_password: str = Field(min_length=8, max_length=255)

    @model_validator(mode="after")
    def _validate(self) -> "ResetTenantUserPasswordRequest":
        self.new_password = _validate_password(self.new_password)
        return self


class ProviderProfileRequest(CamelModel):
    """Optional provider sub-payload when creating a staff user."""

    location_ids: list[str] = Field(default_factory=list)
    service_ids: list[str] = Field(default_factory=list)
    is_bookable_online: bool = True


class CreateProviderRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    user_id: str | None = Field(default=None, max_length=36)
    location_ids: list[str] = Field(default_factory=list)
    service_ids: list[str] = Field(default_factory=list)
    is_bookable_online: bool = True

    @model_validator(mode="after")
    def _validate(self) -> "CreateProviderRequest":
        if self.email:
            self.email = _validate_email(self.email)
        return self


class UpdateProviderRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: str | None = Field(default=None, max_length=255)
    user_id: str | None = Field(default=None, max_length=36)
    location_ids: list[str] | None = None
    service_ids: list[str] | None = None
    service_locations: dict[str, list[str]] | None = None
    is_active: bool | None = None
    is_bookable_online: bool | None = None
    booking_slug: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    availability_label: str | None = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def _validate(self) -> "UpdateProviderRequest":
        if self.email:
            self.email = _validate_email(self.email)
        return self


class CreateStaffRequest(CamelModel):
    """Combined user-plus-optional-provider creation."""

    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    role: str = Field(min_length=1, max_length=32)
    # Left out, the person is emailed an invitation to choose their own password.
    initial_password: str | None = Field(default=None, min_length=8, max_length=255)
    phone: str | None = Field(default=None, max_length=40)
    avatar_url: str | None = Field(default=None, max_length=2000)
    provider: ProviderProfileRequest | None = None

    @model_validator(mode="after")
    def _validate(self) -> "CreateStaffRequest":
        self.email = _validate_email(self.email)
        self.role = _validate_role(self.role)
        self.initial_password = _validate_password(self.initial_password) if self.initial_password else None
        self.phone = _normalize_optional(self.phone)
        self.avatar_url = _normalize_optional(self.avatar_url)
        return self


class CreateStaffResponse(CamelModel):
    user: TenantUserSummaryResponse
    provider: ProviderSummaryResponse | None = None


# ---------------------------------------------------------------------------
# Provider weekly schedule (Phase C)
# ---------------------------------------------------------------------------


def _validate_time_string(value: str, field: str) -> str:
    parts = value.split(":")
    if len(parts) != 2:
        raise ValueError(f"{field} must use HH:MM format")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
    except ValueError as exc:
        raise ValueError(f"{field} must use HH:MM format") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"{field} must be a valid time of day")
    return f"{hour:02d}:{minute:02d}"


class ProviderScheduleEntryRequest(CamelModel):
    weekday: int = Field(ge=0, le=6)
    location_id: str | None = None
    start_time: str
    end_time: str
    is_active: bool = True
    blocked_service_ids: list[str] | None = None

    @model_validator(mode="after")
    def _validate(self) -> "ProviderScheduleEntryRequest":
        self.start_time = _validate_time_string(self.start_time, "startTime")
        self.end_time = _validate_time_string(self.end_time, "endTime")
        if self.end_time <= self.start_time:
            raise ValueError("endTime must be after startTime")
        return self


class ProviderScheduleEntryResponse(CamelModel):
    id: str
    weekday: int
    location_id: str | None = None
    start_time: str
    end_time: str
    is_active: bool = True
    blocked_service_ids: list[str] | None = None


class ProviderScheduleResponse(CamelModel):
    provider_id: str
    entries: list[ProviderScheduleEntryResponse]


class WorkHoursSummary(CamelModel):
    hours_per_week: float = 0
    working_days: int = 0
    upcoming_overrides_count: int = 0


class ScheduleConflictWarning(CamelModel):
    type: str  # "outside_business_hours" | "business_hours_disabled" | "day_closed"
    weekday: int
    message: str


class WorkHoursResponse(CamelModel):
    provider_id: str
    location_id: str | None = None
    regular_hours: list[ProviderScheduleEntryResponse]
    date_overrides: list["ProviderTimeOffResponse"]
    summary: WorkHoursSummary
    warnings: list[ScheduleConflictWarning] = Field(default_factory=list)


class ReplaceProviderScheduleRequest(CamelModel):
    entries: list[ProviderScheduleEntryRequest] = Field(default_factory=list)
    location_id: str | None = None  # scope: null = "Both locations", specific id = that location only


class CopyDayRequest(CamelModel):
    source_day: int = Field(ge=0, le=6)
    target_days: list[int] = Field(default_factory=list)
    location_id: str | None = None
    blocked_service_ids: list[str] | None = None


# ---------------------------------------------------------------------------
# Provider time off (Phase D)
# ---------------------------------------------------------------------------


class ProviderTimeOffResponse(CamelModel):
    id: str
    provider_id: str
    location_id: str | None = None
    starts_at: datetime
    ends_at: datetime
    reason: str | None = None
    override_type: str = "closed"
    start_time: str | None = None
    end_time: str | None = None
    blocked_service_ids: list[str] | None = None


class ProviderTimeOffListResponse(CamelModel):
    items: list[ProviderTimeOffResponse]


class CreateProviderTimeOffRequest(CamelModel):
    starts_at: datetime
    ends_at: datetime
    reason: str | None = Field(default=None, max_length=500)
    override_type: str = "closed"
    start_time: str | None = None
    end_time: str | None = None
    location_id: str | None = None
    blocked_service_ids: list[str] | None = None

    @model_validator(mode="after")
    def _validate(self) -> "CreateProviderTimeOffRequest":
        if self.ends_at <= self.starts_at:
            raise ValueError("endsAt must be after startsAt")
        if self.override_type == "custom_hours":
            if not self.start_time or not self.end_time:
                raise ValueError("startTime and endTime required for custom_hours")
            self.start_time = _validate_time_string(self.start_time, "startTime")
            self.end_time = _validate_time_string(self.end_time, "endTime")
            if self.end_time <= self.start_time:
                raise ValueError("endTime must be after startTime")
        return self


class UpdateProviderTimeOffRequest(CamelModel):
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    reason: str | None = Field(default=None, max_length=500)
    override_type: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    location_id: str | None = None
    blocked_service_ids: list[str] | None = None


class UpdateMetaConversionsRequest(CamelModel):
    """The Meta Conversions API token for the business's Pixel. Write-only: it is never returned."""

    access_token: str = Field(min_length=20, max_length=1000, pattern=r"^[A-Za-z0-9_\-|.]+$")
    test_event_code: str | None = Field(default=None, max_length=64, pattern=r"^[A-Za-z0-9_-]*$")

    @field_validator("access_token", "test_event_code", mode="before")
    @classmethod
    def _strip(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class AdTrackingStatusResponse(CamelModel):
    meta_connected: bool = False
    meta_test_mode: bool = False
    meta_sent_count: int = 0
    meta_pending_count: int = 0
    meta_failed_count: int = 0
    meta_last_sent_at: datetime | None = None
    meta_last_error: str | None = None
