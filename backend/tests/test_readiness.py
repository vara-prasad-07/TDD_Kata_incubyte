def test_ready_identifies_release_without_caching(auth_api, monkeypatch):
    client, _ = auth_api
    monkeypatch.setenv("IRL_RELEASE", "tested-commit")
    response = client.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "release": "tested-commit"}
    assert response.headers["cache-control"] == "no-store"


def test_missing_tables_do_not_expose_database_errors(empty_api):
    client, *_ = empty_api
    assert client.get("/health").json() == {"status": "healthy"}
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"detail": "Service unavailable"}


def test_missing_signing_key_fails_readiness(auth_api, monkeypatch):
    client, _ = auth_api
    monkeypatch.delenv("JWT_SECRET_KEY")
    assert client.get("/api/ready").status_code == 503
