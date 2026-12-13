"""Conditional changes against the event details seen by the caller."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from app.models import Booking, Event


def snapshot(client, path, headers):
    data = client.get(path, headers=headers).json()
    revision = data.pop("revision", "unversioned")
    del data["id"], data["seats_available"]
    return data, {**headers, "Event-Revision": revision}


@pytest.mark.parametrize("action", ["book", "edit"])
def test_unconditional_writes_are_rejected(seats_api, action):
    client, _, headers, _, event_id = seats_api
    path = f"/api/events/{event_id}"
    details, _ = snapshot(client, path, headers)
    if action == "book":
        result = client.post(path + "/book", json={"tickets": 1}, headers=headers)
    else:
        result = client.put(path, json={**details, "name": "Changed"}, headers=headers)
    assert result.status_code == 428


def test_price_change_requires_new_confirmation_and_preserves_replay(seats_api):
    client, sessions, headers, _, event_id = seats_api
    path = f"/api/events/{event_id}"
    details, original = snapshot(client, path, headers)
    booked = {**original, "Idempotency-Key": "completed"}
    first = client.post(path + "/book", headers=booked, json={"tickets": 1})
    assert first.status_code == 201
    assert (
        client.put(
            path, headers=original, json={**details, "ticket_price": "35.00"}
        ).status_code
        == 200
    )
    stale = client.post(path + "/book", headers=original, json={"tickets": 2})
    assert stale.status_code == 409
    with sessions() as session:
        assert session.get(Event, event_id).seats_available == 4
        assert session.query(Booking).count() == 1
    assert (
        client.post(path + "/book", headers=booked, json={"tickets": 1}).json()
        == first.json()
    )
    _, current = snapshot(client, path, headers)
    changed = client.post(
        path + "/book",
        headers={**current, "Idempotency-Key": "completed"},
        json={"tickets": 1},
    )
    assert changed.status_code == 409
    confirmed = client.post(path + "/book", headers=current, json={"tickets": 2})
    assert confirmed.status_code == 201
    assert confirmed.json()["total_price"] == "70.00"


def test_two_editors_cannot_overwrite_one_another(seats_api):
    client, _, headers, _, event_id = seats_api
    path = f"/api/events/{event_id}"
    details, loaded = snapshot(client, path, headers)
    barrier = Barrier(2)

    def edit(change):
        barrier.wait(timeout=10)
        return client.put(path, headers=loaded, json={**details, **change})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(edit, [{"venue": "New hall"}, {"name": "New title"}]))
    assert sorted(r.status_code for r in results) == [200, 412]
    saved, updated = snapshot(client, path, headers)
    assert updated != loaded
    assert saved in [{**details, "venue": "New hall"}, {**details, "name": "New title"}]
