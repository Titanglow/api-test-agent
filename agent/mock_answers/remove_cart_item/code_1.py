def test_remove_cart_item_01(client, new_user):
    headers = new_user()
    client.post("/cart/items", json={"product_id": 1, "quantity": 2}, headers=headers)
    r = client.delete("/cart/items/1", headers=headers)
    assert r.status_code == 204
    assert client.get("/cart", headers=headers).json()["items"] == []


def test_remove_cart_item_02(client, new_user):
    r = client.delete("/cart/items/1", headers=new_user())
    assert r.status_code == 404
    assert "detail" in r.json()
