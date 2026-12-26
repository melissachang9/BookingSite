from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.schemas.base import CamelModel

MAX_PRICE_CENTS = 2_000_000
PACKAGE_STATUSES = ("draft", "selling", "stopped")
SALE_PAYMENT_METHODS = ("cash", "external_pos", "manual")


# --- Service groups ---------------------------------------------------------


class ServiceGroupResponse(CamelModel):
    id: str
    name: str
    service_ids: list[str] = Field(default_factory=list)
    service_names: list[str] = Field(default_factory=list)


class ServiceGroupListResponse(CamelModel):
    items: list[ServiceGroupResponse] = Field(default_factory=list)


class CreateServiceGroupRequest(CamelModel):
    name: str = Field(min_length=1, max_length=120)
    service_ids: list[str] = Field(min_length=1, max_length=50)


class UpdateServiceGroupRequest(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    service_ids: list[str] | None = Field(default=None, min_length=1, max_length=50)
    # True stops the group being used in new packages. Credits that already point at it keep working.
    archived: bool | None = None


# --- Packages ---------------------------------------------------------------


class PackageItemInput(CamelModel):
    service_group_id: str
    quantity: int = Field(ge=1, le=100)
    # Add-ons the credit covers at no charge.
    included_add_on_ids: list[str] = Field(default_factory=list, max_length=20)


class PackageItemResponse(CamelModel):
    id: str
    service_group_id: str
    service_group_name: str
    quantity: int
    included_add_on_ids: list[str] = Field(default_factory=list)


class PackageVersionResponse(CamelModel):
    id: str
    version_number: int
    price_cents: int
    compare_at_price_cents: int | None = None
    expiry_months: int | None = None
    deposit_waived: bool
    card_required: bool
    min_days_between: int | None = None
    sell_from: datetime | None = None
    sell_until: datetime | None = None
    link_only: bool
    per_client_limit: int | None = None
    # Set once anyone has bought this version; after that, changes make a new version.
    frozen_at: datetime | None = None
    items: list[PackageItemResponse] = Field(default_factory=list)


class PackageResponse(CamelModel):
    id: str
    name: str
    description: str | None = None
    status: Literal["draft", "selling", "stopped"]
    current_version: PackageVersionResponse
    created_at: datetime
    updated_at: datetime


class PackageListResponse(CamelModel):
    items: list[PackageResponse] = Field(default_factory=list)


def _check_window(sell_from: datetime | None, sell_until: datetime | None) -> None:
    if sell_from is not None and sell_until is not None and sell_until <= sell_from:
        raise ValueError("sellUntil must be after sellFrom.")


class CreatePackageRequest(CamelModel):
    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    price_cents: int = Field(ge=0, le=MAX_PRICE_CENTS)
    compare_at_price_cents: int | None = Field(default=None, ge=0, le=MAX_PRICE_CENTS)
    # Months the credits last after purchase; null = never expire.
    expiry_months: int | None = Field(default=12, ge=1, le=120)
    deposit_waived: bool = True
    card_required: bool = True
    min_days_between: int | None = Field(default=None, ge=0, le=365)
    sell_from: datetime | None = None
    sell_until: datetime | None = None
    link_only: bool = False
    per_client_limit: int | None = Field(default=None, ge=1, le=100)
    items: list[PackageItemInput] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _validate_window(self) -> "CreatePackageRequest":
        _check_window(self.sell_from, self.sell_until)
        return self


class UpdatePackageRequest(CamelModel):
    """Only the fields sent are changed. The name and description save in place. Price, contents and rules save
    in place until someone has bought the package; after that they create a new version, so earlier buyers keep
    what they paid for."""

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    price_cents: int | None = Field(default=None, ge=0, le=MAX_PRICE_CENTS)
    compare_at_price_cents: int | None = Field(default=None, ge=0, le=MAX_PRICE_CENTS)
    expiry_months: int | None = Field(default=None, ge=1, le=120)
    deposit_waived: bool | None = None
    card_required: bool | None = None
    min_days_between: int | None = Field(default=None, ge=0, le=365)
    sell_from: datetime | None = None
    sell_until: datetime | None = None
    link_only: bool | None = None
    per_client_limit: int | None = Field(default=None, ge=1, le=100)
    items: list[PackageItemInput] | None = Field(default=None, min_length=1, max_length=20)

    @model_validator(mode="after")
    def _validate(self) -> "UpdatePackageRequest":
        for field in ("name", "price_cents", "deposit_waived", "card_required", "link_only", "items"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError(f"{field} cannot be empty.")
        _check_window(self.sell_from, self.sell_until)
        return self


class UpdatePackageResponse(PackageResponse):
    # True when this edit created a new version because the previous one had already been bought.
    new_version_created: bool = False


class SetPackageStatusRequest(CamelModel):
    status: Literal["selling", "stopped"]


# --- A client's credits -----------------------------------------------------


class CreditLineResponse(CamelModel):
    item_id: str
    service_group_id: str
    service_group_name: str
    included_add_on_ids: list[str] = Field(default_factory=list)
    total: int
    # Credits still available in the ledger (granted minus reserved, used, expired, refunded or voided).
    remaining: int
    reserved: int
    used: int


class CustomerPackageResponse(CamelModel):
    id: str
    package_id: str
    package_name: str
    version_number: int
    purchased_at: datetime
    expires_at: datetime | None = None
    source: str
    is_test: bool
    payment_id: str | None = None
    status: Literal["active", "used_up", "expired", "voided"]
    lines: list[CreditLineResponse] = Field(default_factory=list)


class CustomerPackageListResponse(CamelModel):
    items: list[CustomerPackageResponse] = Field(default_factory=list)


class SellPackageRequest(CamelModel):
    package_id: str
    payment_method: Literal["cash", "external_pos", "manual"]
    # Receipt or approval number from the terminal, when the payment was taken elsewhere.
    external_reference: str | None = Field(default=None, max_length=128)
    is_test: bool = False


class VoidCustomerPackageRequest(CamelModel):
    reason: str = Field(min_length=1, max_length=500)
