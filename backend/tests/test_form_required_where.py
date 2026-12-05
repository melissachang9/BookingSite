"""Where a form is required: nowhere until chosen, then every service, specific services, or categories."""
from __future__ import annotations

from tests.test_booking_operations import _auth_headers
from tests.test_public_booking import _next_weekday, _service_by_name

BASE = "/api/v1/tenants/brow-beauty-lab"
SCHEMA = {"title": "Check-in", "fields": [{"id": "q", "type": "short_text", "label": "Question", "required": False}]}


def _create(client, headers, **extra) -> dict:
    response = client.post(
        f"{BASE}/forms",
        headers=headers,
        json={"name": "Where test", "scope": "customer", "customerPromptTiming": "pre_booking", "isActive": True, "schema": SCHEMA, **extra},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _required_form_ids(client, service_name: str) -> set[str]:
    service = _service_by_name(client, service_name)
    slot = client.get(f"{BASE}/availability", params={"serviceId": service["id"], "date": _next_weekday(4)}).json()["slots"][0]
    draft = client.post(
        f"{BASE}/booking-drafts",
        json={
            "tenantSlug": "brow-beauty-lab",
            "serviceId": service["id"],
            "providerId": slot["providerId"],
            "locationId": slot["locationId"],
            "startsAt": slot["startAt"],
        },
    ).json()
    return {requirement["formId"] for requirement in draft["formRequirements"]}


def test_a_new_form_is_required_nowhere_until_it_is_told_where(client) -> None:
    headers = _auth_headers(client)
    form = _create(client, headers)

    assert form["appliesToAllServices"] is False
    assert form["serviceIds"] == [] and form["categoryIds"] == []
    assert form["id"] not in _required_form_ids(client, "Brow Shape and Tint")
    assert form["id"] not in _required_form_ids(client, "Signature Facial")


def test_every_service_has_to_be_asked_for(client) -> None:
    headers = _auth_headers(client)
    form = _create(client, headers, appliesToAllServices=True)

    assert form["appliesToAllServices"] is True
    assert form["id"] in _required_form_ids(client, "Brow Shape and Tint")
    assert form["id"] in _required_form_ids(client, "Signature Facial")


def test_specific_services_only_affect_those_services(client) -> None:
    headers = _auth_headers(client)
    brows = _service_by_name(client, "Brow Shape and Tint")
    form = _create(client, headers, serviceIds=[brows["id"]])

    assert form["appliesToAllServices"] is False
    assert form["id"] in _required_form_ids(client, "Brow Shape and Tint")
    assert form["id"] not in _required_form_ids(client, "Signature Facial")


def test_removing_the_last_service_does_not_make_a_form_required_everywhere(client) -> None:
    headers = _auth_headers(client)
    brows = _service_by_name(client, "Brow Shape and Tint")
    form = _create(client, headers, serviceIds=[brows["id"]])

    updated = client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"serviceIds": []})
    assert updated.status_code == 200, updated.text
    assert updated.json()["appliesToAllServices"] is False
    assert form["id"] not in _required_form_ids(client, "Brow Shape and Tint")
    assert form["id"] not in _required_form_ids(client, "Signature Facial")


def test_every_service_can_be_switched_on_and_off(client) -> None:
    headers = _auth_headers(client)
    brows = _service_by_name(client, "Brow Shape and Tint")
    form = _create(client, headers, serviceIds=[brows["id"]])

    on = client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"appliesToAllServices": True})
    assert on.json()["appliesToAllServices"] is True and on.json()["serviceIds"] == []
    assert form["id"] in _required_form_ids(client, "Signature Facial")

    off = client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"appliesToAllServices": False})
    assert off.json()["appliesToAllServices"] is False
    assert form["id"] not in _required_form_ids(client, "Signature Facial")


def test_an_edit_that_does_not_mention_where_leaves_it_alone(client) -> None:
    headers = _auth_headers(client)
    everywhere = _create(client, headers, appliesToAllServices=True)

    renamed = client.patch(f"{BASE}/forms/{everywhere['id']}", headers=headers, json={"name": "Renamed"})
    assert renamed.json()["appliesToAllServices"] is True
    assert everywhere["id"] in _required_form_ids(client, "Signature Facial")


def test_a_service_can_opt_out_of_a_form_required_for_all_services(client) -> None:
    headers = _auth_headers(client)
    brows = _service_by_name(client, "Brow Shape and Tint")
    form = _create(client, headers, appliesToAllServices=True)

    updated = client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"excludedServiceIds": [brows["id"]]})
    assert updated.status_code == 200, updated.text
    assert updated.json()["excludedServiceIds"] == [brows["id"]]
    assert updated.json()["appliesToAllServices"] is True
    assert form["id"] not in _required_form_ids(client, "Brow Shape and Tint")
    assert form["id"] in _required_form_ids(client, "Signature Facial")

    listed = next(item for item in client.get(f"{BASE}/forms", headers=headers).json()["items"] if item["id"] == form["id"])
    assert listed["excludedServiceIds"] == [brows["id"]]

    # Opting back in restores the requirement; an edit that doesn't mention exclusions leaves them alone.
    client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"name": "Renamed"})
    assert form["id"] not in _required_form_ids(client, "Brow Shape and Tint")
    client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"excludedServiceIds": []})
    assert form["id"] in _required_form_ids(client, "Brow Shape and Tint")


def test_a_service_can_opt_out_of_a_category_form(client) -> None:
    headers = _auth_headers(client)
    brows = _service_by_name(client, "Brow Shape and Tint")
    category = client.post(f"{BASE}/service-categories", headers=headers, json={"name": "Opt-out test"})
    assert category.status_code in (200, 201), category.text
    category_id = category.json()["id"]
    moved = client.patch(f"{BASE}/services/{brows['id']}", headers=headers, json={"categoryId": category_id})
    assert moved.status_code == 200, moved.text
    form = _create(client, headers, categoryIds=[category_id])
    assert form["id"] in _required_form_ids(client, "Brow Shape and Tint")

    client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"excludedServiceIds": [brows["id"]]})
    assert form["id"] not in _required_form_ids(client, "Brow Shape and Tint")


def test_opt_outs_are_tenant_scoped_and_validated(client) -> None:
    headers = _auth_headers(client)
    form = _create(client, headers, appliesToAllServices=True)
    response = client.patch(f"{BASE}/forms/{form['id']}", headers=headers, json={"excludedServiceIds": ["not-a-service"]})
    assert response.status_code == 404
