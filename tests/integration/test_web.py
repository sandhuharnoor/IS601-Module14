from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def test_frontend_and_auth_contract():
    with TestClient(app) as client:
        assert "Orbit" in client.get("/").text
        for url in ("/dashboard", "/login", "/register", "/login.html", "/register.html"):
            assert "<form" in client.get(url).text
        for file in ("js/script.js", "css/style.css", "orbit.svg"):
            assert client.get("/static/" + file).status_code == 200
        name = "api" + uuid4().hex[:10]
        data = dict(username=name, first_name="Alex", last_name="Cole", email=f"{name}@example.com",
                    password="OrbitDemo8!", confirm_password="OrbitDemo8!")
        for change in (dict(email="invalid"), dict(password="abc", confirm_password="abc")):
            assert client.post("/register", json={**data, **change}).status_code == 422
        registered = client.post("/register", json=data)
        assert registered.status_code == 201 and "password" not in registered.text
        assert client.post("/register", json=data).status_code == 400
        credentials = dict(email=data["email"], password=data["password"])
        assert client.post("/login", json={**credentials, "password": "x"}).status_code == 401
        token = client.post("/login", json=credentials).json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/calculations", headers=headers).json() == []


def test_calculation_pages_and_id_validation():
    with TestClient(app) as client:
        key = uuid4()
        for action, title in (("view", "Calculation details"), ("edit", "Edit calculation")):
            path = f"/dashboard/{action}/"
            page = client.get(path + str(key))
            assert page.status_code == 200
            assert title in page.text and f'data-id="{key}"' in page.text
            assert client.get(path + "malformed").status_code == 422
            assert client.get(f"/calculations/{key}").status_code == 401
