ADDRESS = {"shipping_address": "서울시 중구 세종대로 110"}


def fill(client, headers):
    client.post("/cart/items", json={"product_id": 1, "quantity": 2}, headers=headers)


def test_create_order_01(client, new_user):
    headers = new_user()
    fill(client, headers)
    r = client.post("/orders", json=ADDRESS, headers=headers)
    assert r.status_code == 201
    order = r.json()
    assert order["total_price"] == sum(x["line_total"] for x in order["items"])
    assert order["shipping_address"] == ADDRESS["shipping_address"]


def test_create_order_02(client, new_user):
    headers = new_user()
    before = client.get("/products/1").json()["stock"]
    fill(client, headers)
    r = client.post("/orders", json=ADDRESS, headers=headers)
    assert r.status_code == 201
    assert client.get("/products/1").json()["stock"] == before - 2


def test_create_order_03(client, new_user):
    headers = new_user()
    fill(client, headers)
    r = client.post("/orders", json=ADDRESS, headers=headers)
    assert r.status_code == 201
    assert client.get("/cart", headers=headers).json()["items"] == []


def test_create_order_04(client, new_user):
    headers = new_user()
    fill(client, headers)
    r = client.post("/orders", json={"shipping_address": "1234"}, headers=headers)
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "shipping_address"]


def test_create_order_05(client, new_user):
    r = client.post("/orders", json=ADDRESS, headers=new_user())
    assert r.status_code == 400
    assert "detail" in r.json()
