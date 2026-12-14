"""Public email verification and recovery, including replay and session revocation."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from sqlalchemy import select

auth = "/api/auth/"
email = {"email": "buyer@example.com"}
account = {**email, "password": "password-one"}


def test_pending_account_cannot_login(auth_api):
    client, _ = auth_api
    assert client.post(auth + "register", json=account).status_code == 201
    assert client.post(auth + "login", json=account).status_code == 403
    data = {**email, "code": client.outbox[-1][2]}
    assert client.post(auth + "verify-reset-code", json=data).status_code == 400
    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(lambda _: client.post(auth + "verify-email", json=data).status_code, range(2)))
    assert sorted(statuses) == [200, 400]
    assert client.post(auth + "login", json=account).status_code == 200


def test_reset_is_private_and_single_use(auth_api):
    client, _ = auth_api
    client.post(auth + "register", json=account)
    result = client.post(auth + "verify-email", json={**email, "code": client.outbox[-1][2]})
    headers = {"Authorization": "Bearer " + result.json()["access_token"]}
    forgot = auth + "forgot-password"
    unknown = client.post(forgot, json={"email": "nobody@example.com"})
    request = client.post(forgot, json=email)
    assert unknown.status_code == request.status_code == 202
    assert unknown.json() == request.json()
    assert len(client.outbox) == 2
    assert client.outbox[-1][1] == "reset"
    data = {**email, "code": client.outbox[-1][2]}
    verified = client.post(auth + "verify-reset-code", json=data)
    assert verified.status_code == 200
    assert client.post(auth + "verify-reset-code", json=data).status_code == 400
    body = {"reset_token": verified.json()["reset_token"], "new_password": "password-two",
            "confirm_password": "password-two", **email}
    assert client.post(auth + "reset-password", json=body).status_code == 204
    assert client.post(auth + "reset-password", json=body).status_code == 400
    assert client.get(auth + "me", headers=headers).status_code == 401
    assert client.post(auth + "login", json=account).status_code == 401
    assert client.post(auth + "login", json={**email, "password": "password-two"}).status_code == 200
    assert client.outbox[-1][1] == "changed"


def test_resend_limits_attempts_and_expiry(auth_api):
    from app.models import EmailVerification
    client, sessions = auth_api
    client.post(auth + "register", json=account)
    code = client.outbox[-1][2]
    assert client.post(auth + "resend-code", json=email).status_code == 202
    assert len(client.outbox) == 1
    with sessions.begin() as db:
        row = db.scalar(select(EmailVerification))
        assert row.code_hash != code
        row.created_at -= timedelta(seconds=31)
    client.post(auth + "resend-code", json=email)
    assert len(client.outbox) == 2
    valid = client.outbox[-1][2]
    path = auth + "verify-email"
    wrong = "111111" if valid != "111111" else "222222"
    for _ in range(5):
        assert client.post(path, json={**email, "code": wrong}).status_code == 400
    assert client.post(path, json={**email, "code": valid}).status_code == 400
    with sessions.begin() as db:
        db.scalar(select(EmailVerification).order_by(EmailVerification.id.desc())).created_at -= timedelta(seconds=31)
    client.post(auth + "resend-code", json=email)
    with sessions.begin() as db:
        db.scalar(select(EmailVerification).order_by(EmailVerification.id.desc())).expires_at -= timedelta(minutes=6)
    assert client.post(path, json={**email, "code": client.outbox[-1][2]}).status_code == 400
