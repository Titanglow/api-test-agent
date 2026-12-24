def test_get_cart_01(client, new_user):
    r = client.get("/cart", headers=new_user())
    assert r.status_code == 200
    assert r.json() == {"items": [], "total_price": 0}


def test_get_cart_02(client, new_user):
    headers = new_user()
    client.post("/cart/items", json={"product_id": 1, "quantity": 2}, headers=headers)
    r = client.get("/cart", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body["total_price"] == sum(x["line_total"] for x in body["items"])


def test_get_cart_03(client):
    r = client.get("/cart")
    assert r.status_code == 401
    assert "detail" in r.json()
