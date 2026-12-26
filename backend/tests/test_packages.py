"""Packages and prepaid credits, slice 1: catalog, versioning, selling and the append-only credit ledger."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_booking_operations import _auth_headers, _create_other_tenant_owner

TENANT = "brow-beauty-lab"
API = f"/api/v1/tenants/{TENANT}"


def _services(client) -> list[dict]:
    return client.get(f"{API}/services").json()["services"]


def _group(client, headers, name: str = "XERF", service_ids: list[str] | None = None) -> dict:
    ids = service_ids or [_services(client)[0]["id"]]
    response = client.post(f"{API}/service-groups", headers=headers, json={"name": name, "serviceIds": ids})
    assert response.status_code == 201, response.text
    return response.json()


def _package(client, headers, group_id: str, **overrides) -> dict:
    body = {
        "name": "XERF Gold",
        "description": "Two sessions",
        "priceCents": 350000,
        "items": [{"serviceGroupId": group_id, "quantity": 2}],
        **overrides,
    }
    response = client.post(f"{API}/packages", headers=headers, json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _selling_package(client, headers, **overrides) -> dict:
    package = _package(client, headers, _group(client, headers)["id"], **overrides)
    started = client.post(f"{API}/packages/{package['id']}/status", headers=headers, json={"status": "selling"})
    assert started.status_code == 200, started.text
    return started.json()


def _customer(client, headers, name: str = "Pat Client") -> str:
    response = client.post("/api/v1/customers", headers=headers, json={"name": name, "email": f"{name.split()[0].lower()}@example.com"})
    assert response.status_code in (200, 201), response.text
    return response.json()["customerId"]


def _sell(client, headers, customer_id: str, package_id: str, **overrides):
    return client.post(
        f"{API}/customers/{customer_id}/packages",
        headers=headers,
        json={"packageId": package_id, "paymentMethod": "cash", **overrides},
    )


def _limited_headers(client, owner, email: str, denied: list[str]) -> dict[str, str]:
    user_id = client.post(
        f"{API}/users",
        headers=owner,
        json={"email": email, "name": "Limited", "role": "staff", "initialPassword": "TempPass123"},
    ).json()["id"]
    client.put(
        f"{API}/users/{user_id}/permissions",
        headers=owner,
        json={"overrides": [{"key": key, "allowed": False} for key in denied]},
    )
    return _auth_headers(client, email, "TempPass123")


def _credit_events(customer_package_id: str) -> list[dict]:
    async def _run() -> list[dict]:
        from sqlalchemy import select

        from app.db.models import CreditEvent
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            rows = (
                await session.scalars(
                    select(CreditEvent)
                    .where(CreditEvent.customer_package_id == customer_package_id)
                    .order_by(CreditEvent.occurred_at, CreditEvent.id)
                )
            ).all()
            return [{"kind": r.kind, "quantity": r.quantity, "notes": r.notes, "actor": r.actor_name} for r in rows]

    return asyncio.run(_run())


# --- Service groups ---------------------------------------------------------


def test_service_groups_can_be_created_edited_and_archived(client) -> None:
    owner = _auth_headers(client)
    first, second = _services(client)[:2]
    group = _group(client, owner, "Skin visits", [first["id"]])
    assert group["serviceNames"] == [first["name"]]

    renamed = client.patch(
        f"{API}/service-groups/{group['id']}",
        headers=owner,
        json={"name": "Skin & Wellness", "serviceIds": [first["id"], second["id"]]},
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Skin & Wellness"
    assert set(renamed.json()["serviceIds"]) == {first["id"], second["id"]}

    duplicate = client.post(
        f"{API}/service-groups", headers=owner, json={"name": "skin & wellness", "serviceIds": [first["id"]]}
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "service_group_exists"

    archived = client.patch(f"{API}/service-groups/{group['id']}", headers=owner, json={"archived": True})
    assert archived.status_code == 200
    assert client.get(f"{API}/service-groups", headers=owner).json()["items"] == []


def test_service_group_rejects_unknown_services(client) -> None:
    owner = _auth_headers(client)
    response = client.post(f"{API}/service-groups", headers=owner, json={"name": "Ghost", "serviceIds": ["nope"]})
    assert response.status_code == 422


# --- Package catalog --------------------------------------------------------


def test_create_package_starts_as_a_draft_with_defaults(client) -> None:
    owner = _auth_headers(client)
    package = _package(client, owner, _group(client, owner)["id"])
    assert package["status"] == "draft"
    version = package["currentVersion"]
    assert version["versionNumber"] == 1
    assert version["priceCents"] == 350000
    assert version["expiryMonths"] == 12
    assert version["depositWaived"] is True
    assert version["cardRequired"] is True
    assert version["frozenAt"] is None
    assert [(i["serviceGroupName"], i["quantity"]) for i in version["items"]] == [("XERF", 2)]


def test_package_validation_failures(client) -> None:
    owner = _auth_headers(client)
    group_id = _group(client, owner)["id"]
    item = {"serviceGroupId": group_id, "quantity": 1}
    for body in (
        {"name": "", "priceCents": 100, "items": [item]},
        {"name": "A", "priceCents": -1, "items": [item]},
        {"name": "A", "priceCents": 100, "items": []},
        {"name": "A", "priceCents": 100, "items": [{"serviceGroupId": group_id, "quantity": 0}]},
        {"name": "A", "priceCents": 100, "items": [item, item]},
        {"name": "A", "priceCents": 100, "items": [{"serviceGroupId": "missing", "quantity": 1}]},
        {"name": "A", "priceCents": 100, "items": [{**item, "includedAddOnIds": ["missing"]}]},
        {"name": "A", "priceCents": 100, "expiryMonths": 0, "items": [item]},
        {
            "name": "A",
            "priceCents": 100,
            "items": [item],
            "sellFrom": "2027-02-01T00:00:00Z",
            "sellUntil": "2027-01-01T00:00:00Z",
        },
    ):
        assert client.post(f"{API}/packages", headers=owner, json=body).status_code == 422, body


def test_status_moves_are_checked(client) -> None:
    owner = _auth_headers(client)
    package = _package(client, owner, _group(client, owner)["id"])
    path = f"{API}/packages/{package['id']}/status"
    assert client.post(path, headers=owner, json={"status": "stopped"}).status_code == 409  # draft cannot be stopped
    assert client.post(path, headers=owner, json={"status": "selling"}).status_code == 200
    assert client.post(path, headers=owner, json={"status": "selling"}).status_code == 409
    assert client.post(path, headers=owner, json={"status": "stopped"}).status_code == 200
    assert client.post(path, headers=owner, json={"status": "selling"}).status_code == 200


def test_unsold_package_edits_in_place_without_a_new_version(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    response = client.patch(f"{API}/packages/{package['id']}", headers=owner, json={"priceCents": 300000})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["newVersionCreated"] is False
    assert body["currentVersion"]["versionNumber"] == 1
    assert body["currentVersion"]["priceCents"] == 300000


# --- Versioning -------------------------------------------------------------


def test_editing_a_sold_package_makes_a_new_version_and_earlier_buyers_keep_theirs(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)
    sold = _sell(client, owner, customer_id, package["id"])
    assert sold.status_code == 201, sold.text

    other_group = _group(client, owner, "Pro Glow", [_services(client)[1]["id"]])
    edited = client.patch(
        f"{API}/packages/{package['id']}",
        headers=owner,
        json={
            "name": "XERF Gold (2027)",
            "priceCents": 400000,
            "items": [{"serviceGroupId": other_group["id"], "quantity": 3}],
        },
    )
    assert edited.status_code == 200, edited.text
    body = edited.json()
    assert body["newVersionCreated"] is True
    assert body["name"] == "XERF Gold (2027)"  # labels save in place
    assert body["currentVersion"]["versionNumber"] == 2
    assert body["currentVersion"]["priceCents"] == 400000
    assert body["currentVersion"]["frozenAt"] is None

    held = client.get(f"{API}/customers/{customer_id}/packages", headers=owner).json()["items"][0]
    assert held["versionNumber"] == 1
    assert [(line["serviceGroupName"], line["total"], line["remaining"]) for line in held["lines"]] == [("XERF", 2, 2)]

    # A new buyer gets version 2.
    second = _sell(client, owner, _customer(client, owner, "Sam Newbuyer"), package["id"])
    assert second.status_code == 201
    assert second.json()["versionNumber"] == 2
    assert second.json()["lines"][0]["serviceGroupName"] == "Pro Glow"
    assert second.json()["lines"][0]["total"] == 3


def test_renaming_alone_never_makes_a_version(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    _sell(client, owner, _customer(client, owner), package["id"])
    response = client.patch(
        f"{API}/packages/{package['id']}", headers=owner, json={"name": "Renamed", "description": "New words"}
    )
    body = response.json()
    assert body["newVersionCreated"] is False
    assert body["currentVersion"]["versionNumber"] == 1
    assert body["name"] == "Renamed"


def test_sending_unchanged_values_after_a_sale_does_not_make_a_version(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    _sell(client, owner, _customer(client, owner), package["id"])
    group_id = package["currentVersion"]["items"][0]["serviceGroupId"]
    response = client.patch(
        f"{API}/packages/{package['id']}",
        headers=owner,
        json={"priceCents": 350000, "items": [{"serviceGroupId": group_id, "quantity": 2}]},
    )
    assert response.json()["newVersionCreated"] is False
    assert response.json()["currentVersion"]["versionNumber"] == 1


def test_stopping_sales_leaves_credits_alone(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)
    _sell(client, owner, customer_id, package["id"])
    assert client.post(f"{API}/packages/{package['id']}/status", headers=owner, json={"status": "stopped"}).status_code == 200

    blocked = _sell(client, owner, _customer(client, owner, "Late Buyer"), package["id"])
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "package_not_for_sale"

    held = client.get(f"{API}/customers/{customer_id}/packages", headers=owner).json()["items"][0]
    assert held["status"] == "active"
    assert held["lines"][0]["remaining"] == 2


# --- Selling and the credit ledger ------------------------------------------


def test_selling_grants_credits_records_the_payment_and_freezes_the_version(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)

    response = _sell(client, owner, customer_id, package["id"], externalReference="REC-1")
    assert response.status_code == 201, response.text
    purchase = response.json()
    assert purchase["status"] == "active"
    assert purchase["source"] == "staff"
    assert purchase["lines"][0]["remaining"] == 2
    assert purchase["paymentId"]
    # 12-month default expiry, counted from today.
    expires = datetime.fromisoformat(purchase["expiresAt"].replace("Z", "+00:00"))
    assert timedelta(days=360) < expires - datetime.now(timezone.utc) < timedelta(days=370)

    assert [e["kind"] for e in _credit_events(purchase["id"])] == ["granted"]
    refreshed = client.get(f"{API}/packages/{package['id']}", headers=owner).json()
    assert refreshed["currentVersion"]["frozenAt"] is not None

    transactions = client.get(f"{API}/payments/transactions", headers=owner)
    if transactions.status_code == 200:
        assert any(row.get("amountCents") == 350000 for row in transactions.json().get("items", transactions.json().get("transactions", [])))


def test_never_expiring_packages_have_no_expiry(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner, expiryMonths=None)
    purchase = _sell(client, owner, _customer(client, owner), package["id"]).json()
    assert purchase["expiresAt"] is None


def test_selling_a_draft_or_out_of_window_package_is_refused(client) -> None:
    owner = _auth_headers(client)
    group_id = _group(client, owner)["id"]
    draft = _package(client, owner, group_id)
    customer_id = _customer(client, owner)
    assert _sell(client, owner, customer_id, draft["id"]).status_code == 409

    future = _package(
        client, owner, group_id, name="Future promo", sellFrom=(datetime.now(timezone.utc) + timedelta(days=5)).isoformat()
    )
    client.post(f"{API}/packages/{future['id']}/status", headers=owner, json={"status": "selling"})
    assert _sell(client, owner, customer_id, future["id"]).status_code == 409

    ended = _package(
        client, owner, group_id, name="Old promo", sellUntil=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    )
    client.post(f"{API}/packages/{ended['id']}/status", headers=owner, json={"status": "selling"})
    assert _sell(client, owner, customer_id, ended["id"]).status_code == 409


def test_per_client_limit_ignores_voided_purchases(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner, perClientLimit=1)
    customer_id = _customer(client, owner)
    first = _sell(client, owner, customer_id, package["id"])
    assert first.status_code == 201
    again = _sell(client, owner, customer_id, package["id"])
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "package_limit_reached"

    client.post(f"{API}/customer-packages/{first.json()['id']}/void", headers=owner, json={"reason": "Test sale"})
    assert _sell(client, owner, customer_id, package["id"]).status_code == 201


def test_void_takes_back_credits_with_compensating_events_and_never_edits(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    purchase = _sell(client, owner, _customer(client, owner), package["id"], isTest=True).json()
    assert purchase["isTest"] is True

    voided = client.post(
        f"{API}/customer-packages/{purchase['id']}/void", headers=owner, json={"reason": "  Entered by mistake "}
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "voided"
    assert voided.json()["lines"][0]["remaining"] == 0
    assert voided.json()["lines"][0]["total"] == 2  # history stays

    events = _credit_events(purchase["id"])
    assert [(e["kind"], e["quantity"]) for e in events] == [("granted", 2), ("voided", -2)]
    assert events[1]["notes"] == "Entered by mistake"
    assert events[1]["actor"]

    again = client.post(f"{API}/customer-packages/{purchase['id']}/void", headers=owner, json={"reason": "x"})
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_voided"


def test_credit_events_cannot_be_updated_or_deleted(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    purchase = _sell(client, owner, _customer(client, owner), package["id"]).json()

    async def _tamper() -> None:
        from sqlalchemy import select

        from app.db.models import CreditEvent
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            event = await session.scalar(select(CreditEvent).where(CreditEvent.customer_package_id == purchase["id"]))
            event.quantity = 99
            with pytest.raises(ValueError, match="append-only"):
                await session.flush()
            await session.rollback()
            event = await session.scalar(select(CreditEvent).where(CreditEvent.customer_package_id == purchase["id"]))
            await session.delete(event)
            with pytest.raises(ValueError, match="append-only"):
                await session.flush()
            await session.rollback()

    asyncio.run(_tamper())
    assert [(e["kind"], e["quantity"]) for e in _credit_events(purchase["id"])] == [("granted", 2)]


def test_reserved_credits_block_a_void_until_released(client) -> None:
    """A reservation is a ledger event too; slice 4 writes them. Voiding must not strand one."""
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    purchase = _sell(client, owner, _customer(client, owner), package["id"]).json()
    item_id = purchase["lines"][0]["itemId"]

    async def _event(kind: str, quantity: int) -> None:
        from app.db.models import CreditEvent
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            session.add(
                CreditEvent(
                    tenant_id=purchase_tenant_id,
                    customer_package_id=purchase["id"],
                    version_item_id=item_id,
                    kind=kind,
                    quantity=quantity,
                    actor_type="system",
                    occurred_at=datetime.now(timezone.utc),
                )
            )
            await session.commit()

    async def _tenant_id() -> str:
        from sqlalchemy import select

        from app.db.models import CustomerPackage
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            return await session.scalar(select(CustomerPackage.tenant_id).where(CustomerPackage.id == purchase["id"]))

    purchase_tenant_id = asyncio.run(_tenant_id())
    asyncio.run(_event("reserved", -1))
    held = client.get(f"{API}/customers/{purchase['id'] and _customer(client, owner, 'Nobody')}/packages", headers=owner)
    assert held.status_code == 200

    blocked = client.post(f"{API}/customer-packages/{purchase['id']}/void", headers=owner, json={"reason": "x"})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "credits_reserved"

    asyncio.run(_event("released", 1))
    assert client.post(f"{API}/customer-packages/{purchase['id']}/void", headers=owner, json={"reason": "x"}).status_code == 200


def test_expired_credits_are_not_active(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)
    purchase = _sell(client, owner, customer_id, package["id"]).json()

    async def _expire() -> None:
        from sqlalchemy import update

        from app.db.models import CustomerPackage
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            await session.execute(
                update(CustomerPackage)
                .where(CustomerPackage.id == purchase["id"])
                .values(expires_at=datetime.now(timezone.utc) - timedelta(days=1))
            )
            await session.commit()

    asyncio.run(_expire())
    held = client.get(f"{API}/customers/{customer_id}/packages", headers=owner).json()["items"][0]
    assert held["status"] == "expired"


def test_add_months_clamps_to_month_end() -> None:
    from app.services.packages import add_months

    assert add_months(datetime(2027, 1, 31, tzinfo=timezone.utc), 1) == datetime(2027, 2, 28, tzinfo=timezone.utc)
    assert add_months(datetime(2027, 3, 15, tzinfo=timezone.utc), 12) == datetime(2028, 3, 15, tzinfo=timezone.utc)
    assert add_months(datetime(2027, 11, 30, tzinfo=timezone.utc), 3) == datetime(2028, 2, 29, tzinfo=timezone.utc)


# --- Permissions and tenant isolation ---------------------------------------


def test_permissions_gate_each_action(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)
    group_id = package["currentVersion"]["items"][0]["serviceGroupId"]
    body = {"name": "X", "priceCents": 100, "items": [{"serviceGroupId": group_id, "quantity": 1}]}

    # Default staff: can see and sell, cannot build.
    staff = _limited_headers(client, owner, "front@browbeautylab.test", [])
    assert client.get(f"{API}/packages", headers=staff).status_code == 200
    assert client.post(f"{API}/packages", headers=staff, json=body).status_code == 403
    assert client.patch(f"{API}/packages/{package['id']}", headers=staff, json={"name": "Y"}).status_code == 403
    assert client.post(f"{API}/service-groups", headers=staff, json={"name": "Z", "serviceIds": ["x"]}).status_code == 403
    assert client.post(f"{API}/packages/{package['id']}/status", headers=staff, json={"status": "stopped"}).status_code == 403
    assert _sell(client, staff, customer_id, package["id"]).status_code == 201

    no_sell = _limited_headers(client, owner, "nosell@browbeautylab.test", ["packages.sell"])
    assert _sell(client, no_sell, customer_id, package["id"]).status_code == 403
    assert client.post(f"{API}/customer-packages/anything/void", headers=no_sell, json={"reason": "x"}).status_code == 403

    no_view = _limited_headers(client, owner, "noview@browbeautylab.test", ["packages.view"])
    assert client.get(f"{API}/packages", headers=no_view).status_code == 403
    assert client.get(f"{API}/customers/{customer_id}/packages", headers=no_view).status_code == 403

    assert client.get(f"{API}/packages").status_code == 401


def test_other_tenants_cannot_see_or_touch_packages(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    customer_id = _customer(client, owner)
    purchase = _sell(client, owner, customer_id, package["id"]).json()
    group_id = package["currentVersion"]["items"][0]["serviceGroupId"]

    email, password = _create_other_tenant_owner(client)
    other = _auth_headers(client, email, password)
    other_api = "/api/v1/tenants/other-tenant"

    assert client.get(f"{other_api}/packages", headers=other).json()["items"] == []
    assert client.get(f"{other_api}/service-groups", headers=other).json()["items"] == []
    assert client.get(f"{other_api}/packages/{package['id']}", headers=other).status_code == 404
    assert client.patch(f"{other_api}/packages/{package['id']}", headers=other, json={"name": "Hijack"}).status_code == 404
    assert client.post(f"{other_api}/packages/{package['id']}/status", headers=other, json={"status": "stopped"}).status_code == 404
    assert client.get(f"{other_api}/customers/{customer_id}/packages", headers=other).status_code == 404
    assert _sell_other(client, other, customer_id, package["id"]).status_code == 404
    assert client.post(f"{other_api}/customer-packages/{purchase['id']}/void", headers=other, json={"reason": "x"}).status_code == 404
    # Another business's service group cannot be put into your package.
    foreign = client.post(
        f"{other_api}/packages",
        headers=other,
        json={"name": "Steal", "priceCents": 100, "items": [{"serviceGroupId": group_id, "quantity": 1}]},
    )
    assert foreign.status_code == 422
    # Nor can you reach into their tenant with your own token.
    assert client.get(f"{other_api}/packages", headers=owner).status_code == 403

    untouched = client.get(f"{API}/customers/{customer_id}/packages", headers=owner).json()["items"][0]
    assert untouched["status"] == "active"
    assert client.get(f"{API}/packages/{package['id']}", headers=owner).json()["name"] == "XERF Gold"


def _sell_other(client, headers, customer_id: str, package_id: str):
    return client.post(
        f"/api/v1/tenants/other-tenant/customers/{customer_id}/packages",
        headers=headers,
        json={"packageId": package_id, "paymentMethod": "cash"},
    )


def test_changes_are_audited(client) -> None:
    owner = _auth_headers(client)
    package = _selling_package(client, owner)
    purchase = _sell(client, owner, _customer(client, owner), package["id"]).json()
    client.patch(f"{API}/packages/{package['id']}", headers=owner, json={"priceCents": 1000})
    client.post(f"{API}/customer-packages/{purchase['id']}/void", headers=owner, json={"reason": "Mistake"})

    async def _actions() -> set[tuple[str, str]]:
        from sqlalchemy import select

        from app.db.models import AuditEvent
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            rows = (
                await session.scalars(
                    select(AuditEvent).where(AuditEvent.entity_type.in_(["package", "customer_package", "service_group"]))
                )
            ).all()
            assert all(row.actor_id and row.actor_name for row in rows)
            return {(row.entity_type, row.action) for row in rows}

    assert {
        ("service_group", "create"),
        ("package", "create"),
        ("package", "set_status"),
        ("package", "update"),
        ("customer_package", "sell"),
        ("customer_package", "void"),
    } <= asyncio.run(_actions())


# --- Business settings ------------------------------------------------------


def test_credit_settings_have_stable_defaults(client) -> None:
    settings = client.get(f"{API}").json()["settings"]
    assert settings["creditNoShowHandling"] == "credit_used"
    assert settings["membershipRolloverCycles"] == 0
    assert settings["membershipRolloverCap"] is None
    assert settings["creditSharing"] == "off"


def test_credit_settings_update_validate_and_audit(client) -> None:
    owner = _auth_headers(client)
    path = f"{API}/credit-settings"
    response = client.patch(
        path,
        headers=owner,
        json={"creditNoShowHandling": "both", "membershipRolloverCycles": 2, "membershipRolloverCap": 4, "creditSharing": "named_people"},
    )
    assert response.status_code == 200, response.text
    settings = response.json()["settings"]
    assert (settings["creditNoShowHandling"], settings["membershipRolloverCycles"]) == ("both", 2)
    assert (settings["membershipRolloverCap"], settings["creditSharing"]) == (4, "named_people")

    # Partial update leaves the rest alone; null clears the cap.
    partial = client.patch(path, headers=owner, json={"creditNoShowHandling": "fee", "membershipRolloverCap": None})
    settings = partial.json()["settings"]
    assert settings["creditNoShowHandling"] == "fee"
    assert settings["membershipRolloverCap"] is None
    assert settings["membershipRolloverCycles"] == 2

    for bad in (
        {"creditNoShowHandling": "free"},
        {"creditNoShowHandling": None},
        {"membershipRolloverCycles": -1},
        {"membershipRolloverCycles": 99},
        {"membershipRolloverCap": 0},
        {"creditSharing": "everyone"},
    ):
        assert client.patch(path, headers=owner, json=bad).status_code == 422, bad

    staff = _limited_headers(client, owner, "settings-staff@browbeautylab.test", [])
    assert client.patch(path, headers=staff, json={"creditSharing": "off"}).status_code == 403

    async def _audited() -> bool:
        from sqlalchemy import select

        from app.db.models import AuditEvent
        from app.db.session import get_session_maker

        async with get_session_maker()() as session:
            rows = (await session.scalars(select(AuditEvent).where(AuditEvent.action == "update_credit_settings"))).all()
            return len(rows) == 2 and all(r.actor_id for r in rows)

    assert asyncio.run(_audited())


def test_credit_settings_are_per_tenant(client) -> None:
    owner = _auth_headers(client)
    client.patch(f"{API}/credit-settings", headers=owner, json={"creditSharing": "transfer"})
    email, password = _create_other_tenant_owner(client)
    other = _auth_headers(client, email, password)
    assert client.get("/api/v1/tenants/other-tenant").json()["settings"]["creditSharing"] == "off"
    assert client.patch(f"{API}/credit-settings", headers=other, json={"creditSharing": "off"}).status_code == 403
