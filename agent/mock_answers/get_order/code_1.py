def order(client, headers):
    client.post("/cart/items", json={"product_id": 1, "quantity": 1}, headers=headers)
    body = {"shipping_address": "서울시 중구 세종대로 110"}
    return client.post("/orders", json=body, headers=headers).json()


def test_get_order_01(client, new_user):
    headers = new_user()
    created = order(client, headers)
    r = client.get(f"/orders/{created['id']}", headers=headers)
    assert r.status_code == 200
    assert r.json() == created


def test_get_order_02(client, new_user):
    r = client.get("/orders/999999", headers=new_user())
    assert r.status_code == 404
    assert "detail" in r.json()


def test_get_order_03(client, new_user):
    created = order(client, new_user())
    r = client.get(f"/orders/{created['id']}", headers=new_user())
    assert r.status_code == 404
    assert "detail" in r.json()
