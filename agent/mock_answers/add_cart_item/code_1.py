def add(client, headers, product_id, quantity):
    body = {"product_id": product_id, "quantity": quantity}
    return client.post("/cart/items", json=body, headers=headers)


def test_add_cart_item_01(client, new_user):
    r = client.post(
        "/cart/items", json={"product_id": 1, "quantity": 3}, headers=new_user()
    )
    assert r.status_code == 201
    item = r.json()["items"][0]
    assert item["product_id"] == 1 and item["quantity"] == 3
    assert item["line_total"] == item["unit_price"] * 3


def test_add_cart_item_02(client, new_user):
    headers = new_user()
    add(client, headers, 1, 2)
    r = client.post("/cart/items", json={"product_id": 1, "quantity": 1}, headers=headers)
    assert r.status_code == 201
    assert [x["quantity"] for x in r.json()["items"]] == [3]


def test_add_cart_item_03(client, new_user):
    r = client.post(
        "/cart/items", json={"product_id": 1, "quantity": 0}, headers=new_user()
    )
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["body", "quantity"]


def test_add_cart_item_04(client, new_user):
    products = client.get("/products", params={"size": 50}).json()["items"]
    product = [p for p in products if p["stock"] < 99][0]
    body = {"product_id": product["id"], "quantity": product["stock"] + 1}
    r = client.post("/cart/items", json=body, headers=new_user())
    assert r.status_code == 409
    assert "detail" in r.json()


def test_add_cart_item_05(client, new_user):
    r = client.post(
        "/cart/items", json={"product_id": 999999, "quantity": 1}, headers=new_user()
    )
    assert r.status_code == 404
    assert "detail" in r.json()
