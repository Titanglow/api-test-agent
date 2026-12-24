def test_get_product_01(client):
    listed = client.get("/products").json()["items"][0]
    r = client.get(f"/products/{listed['id']}")
    assert r.status_code == 200
    assert r.json() == listed


def test_get_product_02(client):
    r = client.get("/products/0")
    assert r.status_code == 422
    assert r.json()["detail"][0]["loc"] == ["path", "product_id"]


def test_get_product_03(client):
    r = client.get("/products/999999")
    assert r.status_code == 404
    assert "detail" in r.json()
