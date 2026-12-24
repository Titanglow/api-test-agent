USER = {"email": "user@example.com", "password": "password123", "name": "홍길동"}


def test_login_01(client):
    client.post("/auth/signup", json=USER)
    r = client.post(
        "/auth/login", json={"email": USER["email"], "password": USER["password"]}
    )
    assert r.status_code == 200
    body = r.json()
    assert body["token_type"] == "bearer"
    assert len(body["access_token"]) > 0


def test_login_02(client):
    client.post("/auth/signup", json=USER)
    r = client.post("/auth/login", json={"email": USER["email"], "password": "wrong"})
    assert r.status_code == 401
    assert "detail" in r.json()


def test_login_03(client):
    r = client.post("/auth/login", json={"email": USER["email"]})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "password"]
