"""Use PostgreSQL for persistence and isolate optional Redis and server startup."""
import asyncio
from datetime import timedelta
import runpy
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest
from sqlalchemy.exc import IntegrityError

from app.auth import jwt, redis
from app.main import app
from app.models.user import User
from app.schemas.token import TokenType
from tests.integration.test_routes import login, register


@pytest.fixture
def client():
    with TestClient(app) as session:
        yield session


def test_health_and_failed_form_login(client):
    assert client.get("/health").json() == {"status": "ok"}
    response = client.post("/auth/token", data={"username": uuid4().hex, "password": "Unknown1!"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


def test_registration_constraint_conflict(client):
    # Simulate another registration winning after the duplicate check.
    fields = dict(first_name="Test", last_name="Student", username="raceuser",
                  email="race@example.com", password="StrongDemo1!", confirm_password="StrongDemo1!")
    with patch("sqlalchemy.orm.Session.commit", side_effect=IntegrityError("insert", {}, Exception())):
        response = client.post("/users/register", json=fields)
    assert response.status_code == 409
    assert "already exists" in response.json()["detail"]
    assert client.post("/users/register", json=fields).status_code == 201


def test_bad_identifiers(client):
    headers = login(client, register(client)[0])
    path = "/calculations/not-a-uuid"
    for response in (client.put(path, headers=headers, json={"inputs": [1, 2]}),
                     client.delete(path, headers=headers)):
        assert response.status_code == 400
        assert "Invalid calculation id" in response.json()["detail"]


def test_overflow_cannot_create_or_corrupt_record(client):
    headers = login(client, register(client)[0])
    path = "/calculations"
    large = [1e308, 10]
    failed = client.post(path, headers=headers, json={"type": "multiplication", "inputs": large})
    assert failed.status_code == 400 and failed.json()["detail"] == "Result out of range"
    assert client.get(path, headers=headers).json() == []
    created = client.post(path, headers=headers, json={"type": "multiplication", "inputs": [2, 3]})
    assert created.status_code == 201
    item = path + "/" + created.json()["id"]
    update = client.put(item, headers=headers, json={"inputs": large})
    assert update.status_code == 422 and update.json()["detail"] == "Result out of range"
    assert client.get(item, headers=headers).json() == created.json()


def test_development_entrypoint():
    with patch("uvicorn.run") as serve:
        runpy.run_path("app/main.py", run_name="__main__")
    serve.assert_called_once_with("app.main:app", host="127.0.0.1", port=8001, log_level="info")


@pytest.fixture
def cache(monkeypatch):
    # Exercise the Redis adapter without requiring a live Redis daemon.
    records = {}
    store = AsyncMock()
    store.set.side_effect = lambda key, value, ex: records.update({key: value})
    store.exists.side_effect = lambda key: int(key in records)
    factory = Mock(return_value=store)
    monkeypatch.delattr(redis.get_redis, "redis", raising=False)
    monkeypatch.setattr(redis.aioredis, "from_url", factory)
    try:
        yield store
    finally:
        if hasattr(redis.get_redis, "redis"):
            del redis.get_redis.redis


@pytest.mark.parametrize("kind", [TokenType.ACCESS, TokenType.REFRESH])
def test_revocation_by_unique_token_id(cache, kind):
    uid = uuid4()
    token = jwt.create_token(uid, kind)
    claims = asyncio.run(jwt.decode_token(token, kind))
    assert claims["sub"] == str(uid)
    asyncio.run(redis.add_to_blacklist(claims["jti"], 120))
    cache.set.assert_awaited_once_with("blacklist:" + claims["jti"], "1", ex=120)
    with pytest.raises(HTTPException) as error:
        asyncio.run(jwt.decode_token(token, kind))
    assert error.value.status_code == 401 and "revoked" in error.value.detail
    other = jwt.create_token(uid, kind)
    assert asyncio.run(jwt.decode_token(other, kind))["jti"] != claims["jti"]
    redis.aioredis.from_url.assert_called_once()


def test_invalid_tokens():
    kind = TokenType.ACCESS
    expired = jwt.create_token(uuid4(), kind, timedelta(minutes=-1))
    wrong = jwt.jwt.encode({"type": "refresh", "sub": str(uuid4())},
                           jwt.settings.JWT_SECRET_KEY, algorithm=jwt.settings.ALGORITHM)
    for token, reason in [(expired, "expired"), (wrong, "Invalid token type"), ("broken", "credentials")]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(jwt.decode_token(token, kind))
        assert error.value.status_code == 401 and reason in error.value.detail
    assert User.verify_token(wrong) is None
    assert User.verify_token(jwt.create_token("not-a-uuid", kind)) is None


def test_signing_failure():
    with patch.object(jwt.jwt, "encode", side_effect=RuntimeError("unavailable")):
        with pytest.raises(HTTPException) as error:
            jwt.create_token(uuid4(), TokenType.ACCESS)
    assert error.value.status_code == 500


def test_token_user_lookup(cache, db_session, test_user):
    token = jwt.create_token(test_user.id, TokenType.ACCESS)
    assert asyncio.run(jwt.get_current_user(token, db_session)) is test_user
    test_user.is_active = False
    db_session.flush()
    missing = jwt.create_token(uuid4(), TokenType.ACCESS)
    for candidate, reason in [(token, "Inactive user"), (missing, "User not found")]:
        with pytest.raises(HTTPException) as error:
            asyncio.run(jwt.get_current_user(candidate, db_session))
        assert error.value.status_code == 401 and reason in error.value.detail
    db_session.rollback()
