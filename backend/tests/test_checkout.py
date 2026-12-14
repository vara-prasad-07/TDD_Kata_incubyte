"""Seat holds and simulated payments through the HTTP API."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from app.models import Booking, User
from app.security import create_access_token, get_jwt_settings


@pytest.fixture
def shop(seats_api):
    client, sessions, headers, _, event_id = seats_api
    with sessions.begin() as session:
        guest = User(email="buyer@example.com", password_hash="unused")
        session.add(guest)
        session.flush()
        token = create_access_token(guest.id, get_jwt_settings())
    return client, sessions, headers, {"Authorization": f"Bearer {token}"}, f"/api/events/{event_id}"


def reserve(client, url, headers, tickets=5):
    return client.post(url + "/reserve", headers=headers, json={"tickets": tickets})


def test_reservation_is_private_replayable_and_releases_inventory(shop):
    client, _, owner, other, url = shop
    headers = {**owner, "Idempotency-Key": "same"}
    result = reserve(client, url, headers)
    assert result.status_code == 201
    hold = result.json()
    assert hold["total_price"] == "99.75"
    assert reserve(client, url, headers).json()["id"] == hold["id"]
    path = f"/api/checkout/{hold['id']}"
    data = client.get(path, headers=owner).json()
    remaining = datetime.fromisoformat(data["expires_at"]) - datetime.fromisoformat(data["server_time"])
    assert timedelta(seconds=290) < remaining <= timedelta(minutes=5)
    assert data["status"] == "active"
    assert client.get(path, headers=other).status_code == 404
    assert client.post(path + "/pay", headers=other, json={"method": "upi"}).status_code == 404
    assert client.post(path + "/cancel", headers=other).status_code == 404
    assert client.get(url, headers=other).json()["seats_available"] == 0
    assert client.get("/api/events", headers=other).json()[0]["seats_available"] == 0
    assert client.get("/api/events/search?status=available", headers=other).json() == []
    assert client.get("/api/admin/events/dashboard", headers=owner).json()["available"] == 0
    assert reserve(client, url, other).status_code == 409
    assert client.post(url + "/book", headers=other, json={"tickets": 1}).status_code == 409
    assert client.delete(url, headers=owner).status_code == 409
    assert client.post(path + "/cancel", headers=owner).status_code == 200
    assert client.post(path + "/pay", headers=owner, json={"method": "card"}).status_code == 409
    assert client.get(url, headers=other).json()["seats_available"] == 5
    assert client.delete(url, headers=owner).status_code == 204


def test_expiry_without_browser_or_cleanup_job(shop):
    client, sessions, owner, other, url = shop
    hold = reserve(client, url, owner).json()
    with sessions.begin() as session:
        from app.models import Reservation
        session.get(Reservation, hold["id"]).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    path = f"/api/checkout/{hold['id']}"
    assert client.get(path, headers=owner).json()["status"] == "expired"
    assert client.post(path + "/pay", headers=owner, json={"method": "upi"}).status_code == 409
    assert reserve(client, url, other).status_code == 201


@pytest.mark.parametrize("organizer", [True, False])
def test_payment_retry_double_click_and_refund(shop, organizer):
    client, sessions, admin, buyer, url = shop
    hold = reserve(client, url, buyer, 2).json()
    path = f"/api/checkout/{hold['id']}"
    pay = path + "/pay"
    assert client.post(pay, headers=buyer, json={"method": "card", "amount": 1}).status_code == 422
    declined = client.post(pay, headers=buyer, json={"method": "card", "decline": True})
    assert declined.status_code == 402
    assert client.get(path, headers=buyer).json()["status"] == "active"
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: client.post(pay, headers=buyer, json={"method": "upi"}), range(2)))
    assert [r.status_code for r in results] == [200, 200]
    assert results[0].json()["booking_id"] == results[1].json()["booking_id"]
    with sessions() as session:
        assert session.query(Booking).count() == 1
    assert client.get(url, headers=admin).json()["seats_available"] == 3
    summary = url.replace("/api/", "/api/admin/") + "/summary"
    assert client.get(summary, headers=admin).json()["paid_total"] == "39.90"
    receipt = f"/api/bookings/{results[0].json()['booking_id']}"
    payment = client.get(receipt, headers=buyer).json()["payment"]
    assert payment["method"] == "upi" and payment["status"] == "paid"
    target = url if organizer else receipt
    assert client.post(target + "/cancel", headers=admin if organizer else buyer).status_code == 200
    assert client.get(receipt, headers=buyer).json()["payment"]["status"] == "refunded"
    assert client.get(summary, headers=admin).json()["refunded_total"] == "39.90"


def test_concurrent_buyers_and_organizer_cancellation(shop):
    client, _, admin, buyer, url = shop
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda h: reserve(client, url, h), [admin, buyer]))
    assert sorted(r.status_code for r in responses) == [201, 409]
    winner = next(i for i, r in enumerate(responses) if r.status_code == 201)
    path = f"/api/checkout/{responses[winner].json()['id']}"
    assert client.post(url + "/cancel", headers=admin).status_code == 200
    headers = [admin, buyer][winner]
    assert client.get(path, headers=headers).json()["status"] == "cancelled"
    assert client.post(path + "/pay", headers=headers, json={"method": "wallet"}).status_code == 409
    assert reserve(client, url, buyer).status_code == 409


def test_hold_preserves_quote_and_allows_sales_of_remaining_seats(shop):
    client, _, admin, buyer, url = shop
    event = client.get(url, headers=buyer).json()
    stale = {**buyer, "Event-Revision": "stale"}
    assert reserve(client, url, stale, 2).status_code == 409
    current = {**buyer, "Event-Revision": event["revision"]}
    hold = reserve(client, url, current, 2)
    assert hold.status_code == 201
    changes = {key: event[key] for key in ("event_code", "name", "category", "venue", "starts_at")}
    changes["ticket_price"] = "100.00"
    assert client.put(url, headers=admin, json=changes).status_code == 409
    added = client.post(url + "/add-seats", headers=admin, json={"seats": 1})
    assert added.json()["seats_available"] == 4
    assert client.post(url + "/book", headers=admin, json={"tickets": 4}).status_code == 201
    path = f"/api/checkout/{hold.json()['id']}/pay"
    assert client.post(path, headers=buyer, json={"method": "bank"}).status_code == 200
    assert client.get(url, headers=admin).json()["seats_available"] == 0
