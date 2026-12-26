from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies.auth import require_tenant_permission
from app.db.models import User
from app.db.session import get_db_session
from app.schemas.packages import (
    CreatePackageRequest,
    CreateServiceGroupRequest,
    CustomerPackageListResponse,
    CustomerPackageResponse,
    PackageListResponse,
    PackageResponse,
    SellPackageRequest,
    ServiceGroupListResponse,
    ServiceGroupResponse,
    SetPackageStatusRequest,
    UpdatePackageRequest,
    UpdatePackageResponse,
    UpdateServiceGroupRequest,
    VoidCustomerPackageRequest,
)
from app.services.packages import (
    create_package,
    create_service_group,
    get_package,
    list_customer_packages,
    list_packages,
    list_service_groups,
    sell_package_to_customer,
    set_package_status,
    update_package,
    update_service_group,
    void_customer_package,
)

router = APIRouter(tags=["packages"])

BASE = "/tenants/{tenant_slug}"


@router.get(BASE + "/service-groups", response_model=ServiceGroupListResponse, summary="List service groups")
async def list_service_groups_route(
    tenant_slug: str,
    _: User = Depends(require_tenant_permission("packages.view")),
    session: AsyncSession = Depends(get_db_session),
) -> ServiceGroupListResponse:
    return await list_service_groups(session, tenant_slug)


@router.post(BASE + "/service-groups", response_model=ServiceGroupResponse, status_code=201, summary="Create a service group")
async def create_service_group_route(
    tenant_slug: str,
    payload: CreateServiceGroupRequest,
    actor: User = Depends(require_tenant_permission("packages.manage")),
    session: AsyncSession = Depends(get_db_session),
) -> ServiceGroupResponse:
    return await create_service_group(session, tenant_slug, payload, actor)


@router.patch(BASE + "/service-groups/{group_id}", response_model=ServiceGroupResponse, summary="Edit or archive a service group")
async def update_service_group_route(
    tenant_slug: str,
    group_id: str,
    payload: UpdateServiceGroupRequest,
    actor: User = Depends(require_tenant_permission("packages.manage")),
    session: AsyncSession = Depends(get_db_session),
) -> ServiceGroupResponse:
    return await update_service_group(session, tenant_slug, group_id, payload, actor)


@router.get(BASE + "/packages", response_model=PackageListResponse, summary="List packages")
async def list_packages_route(
    tenant_slug: str,
    _: User = Depends(require_tenant_permission("packages.view")),
    session: AsyncSession = Depends(get_db_session),
) -> PackageListResponse:
    return await list_packages(session, tenant_slug)


@router.post(BASE + "/packages", response_model=PackageResponse, status_code=201, summary="Create a package")
async def create_package_route(
    tenant_slug: str,
    payload: CreatePackageRequest,
    actor: User = Depends(require_tenant_permission("packages.manage")),
    session: AsyncSession = Depends(get_db_session),
) -> PackageResponse:
    return await create_package(session, tenant_slug, payload, actor)


@router.get(BASE + "/packages/{package_id}", response_model=PackageResponse, summary="Get a package")
async def get_package_route(
    tenant_slug: str,
    package_id: str,
    _: User = Depends(require_tenant_permission("packages.view")),
    session: AsyncSession = Depends(get_db_session),
) -> PackageResponse:
    return await get_package(session, tenant_slug, package_id)


@router.patch(BASE + "/packages/{package_id}", response_model=UpdatePackageResponse, summary="Edit a package")
async def update_package_route(
    tenant_slug: str,
    package_id: str,
    payload: UpdatePackageRequest,
    actor: User = Depends(require_tenant_permission("packages.manage")),
    session: AsyncSession = Depends(get_db_session),
) -> UpdatePackageResponse:
    return await update_package(session, tenant_slug, package_id, payload, actor)


@router.post(BASE + "/packages/{package_id}/status", response_model=PackageResponse, summary="Start or stop selling a package")
async def set_package_status_route(
    tenant_slug: str,
    package_id: str,
    payload: SetPackageStatusRequest,
    actor: User = Depends(require_tenant_permission("packages.manage")),
    session: AsyncSession = Depends(get_db_session),
) -> PackageResponse:
    return await set_package_status(session, tenant_slug, package_id, payload.status, actor)


@router.get(
    BASE + "/customers/{customer_id}/packages",
    response_model=CustomerPackageListResponse,
    summary="List the packages and credits a client holds",
)
async def list_customer_packages_route(
    tenant_slug: str,
    customer_id: str,
    _: User = Depends(require_tenant_permission("packages.view")),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerPackageListResponse:
    return await list_customer_packages(session, tenant_slug, customer_id)


@router.post(
    BASE + "/customers/{customer_id}/packages",
    response_model=CustomerPackageResponse,
    status_code=201,
    summary="Sell a package to a client",
)
async def sell_package_route(
    tenant_slug: str,
    customer_id: str,
    payload: SellPackageRequest,
    actor: User = Depends(require_tenant_permission("packages.sell")),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerPackageResponse:
    return await sell_package_to_customer(session, tenant_slug, customer_id, payload, actor)


@router.post(
    BASE + "/customer-packages/{customer_package_id}/void",
    response_model=CustomerPackageResponse,
    summary="Void a mistaken or test package sale",
)
async def void_customer_package_route(
    tenant_slug: str,
    customer_package_id: str,
    payload: VoidCustomerPackageRequest,
    actor: User = Depends(require_tenant_permission("packages.sell")),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerPackageResponse:
    return await void_customer_package(session, tenant_slug, customer_package_id, payload, actor)
