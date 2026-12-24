BODY = {"email": "user@example.com", "password": "password123", "name": "홍길동"}


def test_signup_01(client):
    r = client.post("/auth/signup", json=BODY)
    assert r.status_code == 201
    assert r.json()["email"] == "user@example.com"
    assert r.json()["name"] == "홍길동"


def test_signup_02(client):
    r = client.post("/auth/signup", json={**BODY, "password": "a" * 8})
    assert r.status_code == 201
    assert r.json()["email"] == "user@example.com"


def test_signup_03(client):
    r = client.post("/auth/signup", json={**BODY, "password": "a" * 7})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "password"]


def test_signup_04(client):
    client.post("/auth/signup", json=BODY)
    r = client.post("/auth/signup", json=BODY)
    assert r.status_code == 409
    assert "detail" in r.json()
