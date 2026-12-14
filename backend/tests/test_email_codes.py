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
        statuses = list(
            pool.map(
                lambda _: client.post(auth + "verify-email", json=data).status_code,
                range(2),
            )
        )
    assert sorted(statuses) == [200, 400]
    assert client.post(auth + "login", json=account).status_code == 200


def test_reset_is_private_and_single_use(auth_api):
    client, _ = auth_api
    client.post(auth + "register", json=account)
    result = client.post(
        auth + "verify-email", json={**email, "code": client.outbox[-1][2]}
    )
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
    body = {
        "reset_token": verified.json()["reset_token"],
        "new_password": "password-two",
        "confirm_password": "password-two",
        **email,
    }
    assert client.post(auth + "reset-password", json=body).status_code == 204
    assert client.post(auth + "reset-password", json=body).status_code == 400
    assert client.get(auth + "me", headers=headers).status_code == 401
    assert client.post(auth + "login", json=account).status_code == 401
    assert (
        client.post(
            auth + "login", json={**email, "password": "password-two"}
        ).status_code
        == 200
    )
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
        db.scalar(
            select(EmailVerification).order_by(EmailVerification.id.desc())
        ).created_at -= timedelta(seconds=31)
    client.post(auth + "resend-code", json=email)
    with sessions.begin() as db:
        db.scalar(
            select(EmailVerification).order_by(EmailVerification.id.desc())
        ).expires_at -= timedelta(minutes=6)
    assert (
        client.post(path, json={**email, "code": client.outbox[-1][2]}).status_code
        == 400
    )


def test_missing_mail_settings_and_delivery_failure_leave_no_account(
    auth_api, monkeypatch
):
    from app.services.mail import get_sender
    from app.models import User
    from main import app

    client, sessions = auth_api
    monkeypatch.delenv("GMAIL_ADDRESS", raising=False)
    monkeypatch.delitem(app.dependency_overrides, get_sender)
    assert client.post(auth + "register", json=account).status_code == 503

    def offline(*args):
        raise OSError("private transport details")

    app.dependency_overrides[get_sender] = lambda: offline
    result = client.post(auth + "register", json=account)
    assert result.status_code == 503
    assert "private transport" not in result.text
    with sessions() as db:
        assert db.scalar(select(User)) is None


def test_gmail_delivery_uses_tls_and_app_password(monkeypatch):
    from unittest.mock import MagicMock
    from app.services.mail import get_sender

    monkeypatch.setenv("APP_ENV", "production")
    smtp = MagicMock()
    monkeypatch.setattr("smtplib.SMTP_SSL", smtp)
    monkeypatch.setenv("GMAIL_ADDRESS", "sender@gmail.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "test only fake pass")
    send = get_sender()
    send("guest@example.com", "signup", "012345")
    assert smtp.call_args.args == ("smtp.gmail.com", 465)
    assert smtp.call_args.kwargs["context"].check_hostname
    connection = smtp.return_value.__enter__.return_value
    connection.login.assert_called_once_with("sender@gmail.com", "testonlyfakepass")
    msg = connection.send_message.call_args.args[0]
    assert msg["To"] == "guest@example.com"
    assert "Enter verification code" in msg.get_body(preferencelist=("plain",)).get_content()
    assert "012345" in msg.get_body(preferencelist=("plain",)).get_content()
    assert "012345" in msg.get_body(preferencelist=("html",)).get_content()
    send("guest@example.com", "changed", None)
    assert "changed" in connection.send_message.call_args.args[0]["Subject"]


def test_reset_grant_expires_and_resend_limit_is_persistent(auth_api):
    from app.models import EmailVerification

    client, sessions = auth_api
    client.post(auth + "register", json=account)
    for i in range(5):
        with sessions.begin() as db:
            db.scalar(
                select(EmailVerification).order_by(EmailVerification.id.desc())
            ).created_at -= timedelta(minutes=1)
        client.post(auth + "resend-code", json=email)
    assert len(client.outbox) == 5
    with sessions.begin() as db:
        for row in db.scalars(select(EmailVerification)):
            row.created_at -= timedelta(minutes=16)
    client.post(auth + "forgot-password", json=email)
    result = client.post(
        auth + "verify-reset-code", json={**email, "code": client.outbox[-1][2]}
    )
    token = result.json()["reset_token"]
    with sessions.begin() as db:
        db.scalar(
            select(EmailVerification).where(EmailVerification.purpose == "reset")
        ).expires_at -= timedelta(minutes=6)
    assert (
        client.post(
            auth + "reset-password",
            json={
                **email,
                "reset_token": token,
                "new_password": "replacement",
                "confirm_password": "replacement",
            },
        ).status_code
        == 400
    )


def test_judge_signup_without_gmail_is_local_only(auth_api, monkeypatch):
    from app.services.mail import get_sender
    from main import app

    client, _ = auth_api
    monkeypatch.delitem(app.dependency_overrides, get_sender)
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("PGHOST", "localhost")
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("LOCAL_EMAIL_VERIFICATION", raising=False)
    monkeypatch.delenv("GMAIL_APP_PASSWORD", raising=False)
    assert client.get(auth + "options").json() == {"email_verification": False}
    result = client.post(auth + "register", json=account)
    assert result.status_code == 201
    assert result.json()["verification_required"] is False
    login = client.post(auth + "login", json=account)
    headers = {"Authorization": "Bearer " + login.json()["access_token"]}
    assert client.get(auth + "me", headers=headers).status_code == 200
    assert client.post(auth + "forgot-password", json=email).status_code == 404
    assert client.post(auth + "resend-code", json=email).status_code == 404
    assert not client.outbox
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("LOCAL_EMAIL_VERIFICATION", "off")
    assert client.get(auth + "options").json()["email_verification"] is True
    assert client.post(auth + "login", json=account).status_code == 403
    assert client.get(auth + "me", headers=headers).status_code == 401
    assert client.post(auth + "register", json=account).status_code == 503


def test_local_switch_fails_closed_outside_demo(auth_api, monkeypatch):
    client, _ = auth_api
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("LOCAL_EMAIL_VERIFICATION", "off")
    for mode, host, expected in [
        ("auto", "localhost", True),
        ("production", "localhost", True),
        ("local", "db.example.com", True),
        ("local", "127.0.0.1", False),
        ("local", "db", False),
    ]:
        monkeypatch.setenv("APP_ENV", mode)
        monkeypatch.setenv("PGHOST", host)
        monkeypatch.setenv("PGDATABASE", "irl_demo")
        assert client.get(auth + "options").json()["email_verification"] is expected
    monkeypatch.setenv("VERCEL", "1")
    assert client.get(auth + "options").json()["email_verification"] is True
