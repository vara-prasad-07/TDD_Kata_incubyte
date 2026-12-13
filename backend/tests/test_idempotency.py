"""Retries of successful inventory changes against PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy.orm import Session

from app.models import Booking, Event, User
from app.security import create_access_token, get_jwt_settings


@pytest.mark.parametrize(
    "action,field,status,remaining",
    [
        ("book", "tickets", 201, 3),
        ("add-seats", "seats", 200, 7),
    ],
)
def test_simultaneous_retries_apply_once_and_preserve_result(
    seats_api, action, field, status, remaining
):
    client, sessions, headers, _, event_id = seats_api
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    headers["Idempotency-Key"] = "same-action"
    path = f"/api/events/{event_id}/{action}"

    def submit(_):
        return client.post(path, headers=headers, json={field: 2})

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, retry = pool.map(submit, range(2))
    assert first.status_code == retry.status_code == status
    assert first.json() == retry.json()
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == remaining
        assert session.query(Booking).count() == int(action == "book")

    # Replays must survive later changes to the underlying resource.
    if action == "book":
        assert client.post(
            f"/api/bookings/{first.json()['id']}/cancel", headers=headers
        ).is_success
    else:
        assert client.post(
            path, headers={**headers, "Idempotency-Key": "new"}, json={field: 1}
        ).is_success
    replay = submit(None)
    assert replay.status_code == status
    assert replay.json() == first.json()


@pytest.mark.parametrize("action,field", [("book", "tickets"), ("add-seats", "seats")])
def test_key_rejects_changed_request(seats_api, action, field):
    client, sessions, headers, _, event_id = seats_api
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    headers["Idempotency-Key"] = "one-intent"
    path = f"/api/events/{event_id}/{action}"
    assert client.post(path, headers=headers, json={field: 1}).is_success
    assert client.post(path, headers=headers, json={field: 2}).status_code == 409
    other = f"/api/events/{event_id + 1}/{action}"
    assert client.post(other, headers=headers, json={field: 1}).status_code == 409
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == (
            4 if action == "book" else 6
        )


def test_key_is_per_user_and_only_consumed_on_success(seats_api):
    client, sessions, headers, _, event_id = seats_api
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    headers["Idempotency-Key"] = "shared"
    path = f"/api/events/{event_id}/book"
    assert client.post(path, headers=headers, json={"tickets": 6}).status_code == 409
    first = client.post(path, headers=headers, json={"tickets": 1})
    assert first.status_code == 201
    assert (
        client.post(
            f"/api/events/{event_id}/add-seats", headers=headers, json={"seats": 1}
        ).status_code
        == 409
    )
    with sessions.begin() as session:
        other = User(email="other@example.org", password_hash="unused")
        session.add(other)
        session.flush()
        token = create_access_token(other.id, get_jwt_settings())
    headers["Authorization"] = f"Bearer {token}"
    second = client.post(path, headers=headers, json={"tickets": 1})
    assert second.status_code == 201
    assert second.json()["user_id"] == other.id


@pytest.mark.parametrize("key", ["", " ", "x" * 256])
def test_invalid_key_cannot_create_booking(seats_api, key):
    client, sessions, headers, _, event_id = seats_api
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    headers["Idempotency-Key"] = key
    response = client.post(
        f"/api/events/{event_id}/book", headers=headers, json={"tickets": 1}
    )
    assert response.status_code == 422
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 5


def test_rolled_back_booking_can_be_retried(seats_api, monkeypatch):
    client, sessions, headers, _, event_id = seats_api
    headers["Event-Revision"] = client.get(f"/api/events/{event_id}", headers=headers).json()["revision"]
    headers["Idempotency-Key"] = "retry-commit"
    path = f"/api/events/{event_id}/book"

    def fail_commit(session):
        session.flush()
        raise RuntimeError("Simulated failure")

    with monkeypatch.context() as patch:
        patch.setattr(Session, "commit", fail_commit)
        with pytest.raises(RuntimeError, match="Simulated failure"):
            client.post(path, headers=headers, json={"tickets": 2})
    retry = client.post(path, headers=headers, json={"tickets": 2})
    assert retry.status_code == 201
    with sessions() as session:
        assert session.get(Booking, retry.json()["id"]).tickets == 2
        assert session.get(Event, event_id).seats_available == 3
