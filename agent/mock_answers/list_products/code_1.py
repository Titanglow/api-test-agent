def test_list_products_01(client):
    r = client.get("/products")
    assert r.status_code == 200
    body = r.json()
    ids = [p["id"] for p in body["items"]]
    assert body["page"] == 1 and body["size"] == 10
    assert ids == sorted(ids)


def test_list_products_02(client):
    product = client.get("/products/1").json()
    r = client.get("/products", params={"max_price": product["price"], "size": 50})
    assert r.status_code == 200
    assert product["id"] in [p["id"] for p in r.json()["items"]]


def test_list_products_03(client):
    r = client.get("/products", params={"size": 51})
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["query", "size"]


def test_list_products_04(client):
    r = client.get("/products", params={"min_price": 2, "max_price": 1})
    assert r.status_code == 400
    assert "detail" in r.json()
