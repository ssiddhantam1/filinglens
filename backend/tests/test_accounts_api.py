import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app.db.models import DEFAULT_USER_ID, User
from app.db.session import make_session_factory
from app.main import create_app
from tests.fakes import PDF_BYTES, FakeParser, fake_providers

PASSWORD = "correct horse battery"
SECRET = "test-secret-that-is-at-least-32-characters"


def new_client(settings) -> TestClient:
    app = create_app(settings, parser=FakeParser(), providers=fake_providers())
    return TestClient(app)


def register(client: TestClient, email: str = "ana@example.com", password: str = PASSWORD):
    return client.post("/auth/register", json={"email": email, "password": password})


def sign_in(client: TestClient, email: str = "ana@example.com", password: str = PASSWORD):
    return client.post("/auth/login", json={"email": email, "password": password})


def upload(client: TestClient):
    return client.post("/filings", files={"file": ("acme.pdf", PDF_BYTES, "application/pdf")})


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/filings"),
        ("post", "/filings"),
        ("get", f"/jobs/{uuid.uuid4()}"),
        ("get", f"/filings/{uuid.uuid4()}/chunks"),
        ("get", f"/filings/{uuid.uuid4()}/file"),
        ("post", "/questions"),
        ("get", f"/answers/{uuid.uuid4()}"),
        ("get", "/auth/me"),
    ],
)
def test_every_private_route_needs_a_session(settings, method, path):
    response = new_client(settings).request(method, path)

    assert response.status_code == 401


def test_registering_signs_the_analyst_in(settings):
    client = new_client(settings)

    response = register(client, "  Ana@Example.com ")

    assert response.status_code == 201
    assert response.json()["email"] == "ana@example.com"
    assert client.get("/auth/me").json() == response.json()
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie


def test_signing_out_ends_the_session_and_signing_in_restores_it(settings):
    client = new_client(settings)
    register(client)

    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me").status_code == 401

    assert sign_in(client, "ANA@example.com").status_code == 200
    assert client.get("/auth/me").json()["email"] == "ana@example.com"


@pytest.mark.parametrize(
    ("email", "password"),
    [("ana@example.com", "wrong password"), ("nobody@example.com", PASSWORD)],
)
def test_a_wrong_password_and_an_unknown_email_get_the_same_refusal(settings, email, password):
    client = new_client(settings)
    register(client)
    client.cookies.clear()

    response = sign_in(client, email, password)

    assert response.status_code == 401
    assert response.json() == {"detail": "Wrong email or password."}


def test_an_email_can_be_registered_only_once(settings):
    client = new_client(settings)
    register(client)

    response = register(client, "ANA@EXAMPLE.COM")

    assert response.status_code == 409


@pytest.mark.parametrize(
    ("email", "password"),
    [("not-an-email", PASSWORD), ("ana@example.com", "short"), ("ana@example.com", "x" * 201)],
)
def test_a_bad_email_or_password_is_refused(settings, email, password):
    assert register(new_client(settings), email, password).status_code == 422


def test_registration_can_be_closed(settings):
    closed = settings.model_copy(update={"allow_registration": False})

    response = register(new_client(closed))

    assert response.status_code == 403


def test_the_password_is_not_stored(settings):
    register(new_client(settings))

    with make_session_factory(settings)() as session:
        user = session.scalars(select(User)).one()
    assert user.password_hash and PASSWORD not in user.password_hash


def test_the_first_account_keeps_what_was_uploaded_before_accounts_existed(settings):
    client = new_client(settings)

    first = register(client).json()

    assert first["id"] == str(DEFAULT_USER_ID)


def test_each_later_account_starts_empty_and_sees_only_its_own_filings(settings):
    first, second = new_client(settings), new_client(settings)
    register(first)
    filing_id = upload(first).json()["filing_id"]

    other = register(second, "ben@example.com").json()

    assert other["id"] != str(DEFAULT_USER_ID)
    assert second.get("/filings").json() == []
    assert second.get(f"/filings/{filing_id}/file").status_code == 404
    assert first.get(f"/filings/{filing_id}/file").status_code == 200


def token(secret: str = SECRET, **claims) -> str:
    now = datetime.now(UTC)
    body = {"sub": str(DEFAULT_USER_ID), "exp": now + timedelta(hours=1), **claims}
    return jwt.encode({k: v for k, v in body.items() if v is not None}, secret, algorithm="HS256")


@pytest.mark.parametrize(
    "bad",
    [
        token(secret="another-secret-that-is-also-32-characters"),
        token(exp=datetime.now(UTC) - timedelta(seconds=1)),
        token(exp=None),
        token(sub="not-a-user-id"),
        token(sub=str(uuid.uuid4())),
        jwt.encode({"sub": str(DEFAULT_USER_ID)}, "", algorithm="none"),
        "garbage",
    ],
    ids=["forged", "expired", "endless", "malformed", "no-such-user", "unsigned", "garbage"],
)
def test_a_session_that_cannot_be_trusted_is_refused(settings, bad):
    client = new_client(settings.model_copy(update={"jwt_secret": SecretStr(SECRET)}))
    register(client)
    client.cookies.clear()

    client.cookies.set("filinglens_session", bad)

    assert client.get("/auth/me").status_code == 401


def test_the_default_user_cannot_be_used_before_anyone_registers(settings):
    client = new_client(settings.model_copy(update={"jwt_secret": SecretStr(SECRET)}))
    client.cookies.set("filinglens_session", token())

    assert client.get("/filings").status_code == 401


def test_without_a_configured_secret_sessions_survive_a_restart(settings):
    client = new_client(settings)
    register(client)

    restarted = new_client(settings)
    restarted.cookies = client.cookies

    assert restarted.get("/auth/me").status_code == 200
    assert (settings.data_dir / "jwt_secret").stat().st_mode & 0o777 == 0o600


def test_a_short_secret_is_refused(settings):
    with pytest.raises(ValueError, match="32"):
        new_client(settings.model_copy(update={"jwt_secret": SecretStr("short")}))
