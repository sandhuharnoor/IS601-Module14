"""Exercise the public API with FastAPI and separate database sessions."""
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import app

from app.models.calculation import Calculation
from app.models.user import User


@pytest.fixture
def api():
    with TestClient(app) as client:
        yield client


def register(api):
    name = "student" + uuid4().hex[:12]
    fields = dict(username=name, email=f"{name}@example.com", first_name="Test",
                  last_name="Student", password="DemoPass123!", confirm_password="DemoPass123!")
    response = api.post("/users/register", json=fields)
    assert response.status_code == 201
    assert "password" not in response.text
    return fields, response.json()["id"]


def login(api, fields):
    credentials = {key: fields[key] for key in ("username", "password")}
    response = api.post("/users/login", json=credentials)
    assert response.status_code == 200
    assert "password" not in response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


def test_user_persistence(api, db_session):
    fields, uid = register(api)
    login(api, fields)
    user = db_session.get(User, UUID(uid))
    assert user.email == fields["email"] and user.last_login
    assert user.password != fields["password"]
    assert user.verify_password(fields["password"])
    assert api.post("/users/register", json=fields).status_code == 400
    wrong = dict(username=user.username, password="Incorrect123!")
    assert api.post("/users/login", json=wrong).status_code == 401
    fields["confirm_password"] = "Mismatch123!"
    invalid = api.post("/users/register", json=fields)
    assert invalid.status_code == 422 and fields["password"] not in invalid.text


def test_lifecycle_and_ownership(api, db_session):
    owner, uid = register(api)
    other, other_id = register(api)
    headers = login(api, owner)
    stranger = login(api, other)
    url = "/calculations"
    data = dict(type="division", inputs=[20, 4], user_id=other_id)
    created = api.post(url, json=data, headers=headers)
    assert created.status_code == 201
    record = created.json()
    assert record["user_id"] == uid and record["result"] == 5
    key = UUID(record["id"])
    item = url + "/" + str(key)
    assert db_session.get(Calculation, key).user_id == UUID(uid)
    assert api.get(url, headers=headers).json() == [record]
    assert api.get(url, headers=stranger).json() == []
    for method in ("GET", "PUT", "DELETE"):
        response = api.request(method, item, headers=stranger, json={"inputs": [6, 2]})
        assert response.status_code == 404
    for bad in ({}, {"inputs": [10, 0]}, {"inputs": [1]}):
        failure = api.put(item, headers=headers, json=bad)
        assert failure.status_code == 422 and failure.json()["detail"]
    assert api.get(item, headers=headers).json()["result"] == 5
    updated = api.put(item, headers=headers, json={"inputs": [42, 6]})
    assert updated.status_code == 200 and updated.json()["result"] == 7
    db_session.expire_all()
    assert db_session.get(Calculation, key).result == 7
    assert api.delete(item, headers=headers).status_code == 204
    assert api.get(item, headers=headers).status_code == 404
    db_session.expire_all()
    assert db_session.get(Calculation, key) is None


def test_invalid_requests(api):
    url = "/calculations"
    assert api.get(url).status_code == 401
    headers = login(api, register(api)[0])
    for operation, inputs in [("division", [9, 0]), ("bad", [1, 2]), ("addition", [1])]:
        response = api.post(url, headers=headers, json=dict(type=operation, inputs=inputs))
        assert response.status_code == 422 and response.json()["detail"]
    assert api.get(url + "/invalid", headers=headers).status_code == 400
    assert api.get(url, headers=headers).json() == []


def test_swagger_login(api):
    fields, _ = register(api)
    response = api.post("/auth/token", data={k: fields[k] for k in ("username", "password")})
    assert response.status_code == 200
    token = response.json()["access_token"]
    assert api.get("/calculations", headers={"Authorization": f"Bearer {token}"}).json() == []
    assert api.get("/docs").status_code == 200
    routes = api.get("/openapi.json").json()["paths"]
    assert {"/users/register", "/users/login", "/calculations", "/calculations/{calc_id}"} <= routes.keys()


def test_change_operation_preserves_identity(api):
    headers = login(api, register(api)[0])
    record = api.post("/calculations", headers=headers, json={"type":"addition","inputs":[2,3]}).json()
    path = "/calculations/" + record["id"]
    for kind, result in [("multiplication", 72), ("division", 8), ("subtraction", 21), ("addition", 27)]:
        response = api.put(path, headers=headers, json={"type":kind, "inputs":[24,3]})
        assert response.status_code == 200
        saved = api.get(path, headers=headers).json()
        assert saved == response.json()
        assert saved["type"] == kind and saved["result"] == result
        for key in ("id", "user_id", "created_at"):
            assert record[key] == saved[key]
    for change in ({"type":"bogus"}, {"user_id": str(uuid4())}, {"result": 0}):
        assert api.put(path, headers=headers, json={**change, "inputs":[2,3]}).status_code == 422
    assert api.get(path, headers=headers).json() == saved
