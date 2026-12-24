"""심은 버그가 정확히 하나씩만 동작을 바꾸는지 확인한다.

버그마다 그 버그를 드러내는 요청(probe)을 두고, 모든 버그와 짝지어 실행한다.
"""

import pytest
from fastapi.testclient import TestClient

from shop_api.app import create_app
from shop_api.bugs import BUGS

ADDRESS = {"shipping_address": "서울시 중구 세종대로 110"}


def signup(client, email):
    body = {"email": email, "password": "password123", "name": "홍길동"}
    return client.post("/auth/signup", json=body)


def auth(client, email="a@example.com"):
    signup(client, email)
    r = client.post("/auth/login", json={"email": email, "password": "password123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def order(client, headers):
    client.post("/cart/items", json={"product_id": 1, "quantity": 3}, headers=headers)
    r = client.post("/orders", json=ADDRESS, headers=headers)
    assert r.status_code == 201
    return r.json()["id"]


def duplicate_signup(client):
    signup(client, "a@example.com")
    return signup(client, "a@example.com").status_code


def max_price(client):
    r = client.get("/products", params={"max_price": 12000})
    return [p["price"] for p in r.json()["items"]]


def cart_total(client):
    h = auth(client)
    body = {"product_id": 1, "quantity": 3}
    added = client.post("/cart/items", json=body, headers=h).json()["total_price"]
    return added, client.get("/cart", headers=h).json()["total_price"]


def stock_after_order(client):
    order(client, auth(client))
    return client.get("/products/1").json()["stock"]


def other_users_order(client):
    order_id = order(client, auth(client))
    other = auth(client, "b@example.com")
    return client.get(f"/orders/{order_id}", headers=other).status_code


# 버그 이름: (probe, 정상 결과, 버그 결과)
PROBES = {
    "duplicate-signup": (duplicate_signup, 409, 201),
    "max-price-exclusive": (max_price, [9000, 12000], [9000]),
    "cart-total-ignores-quantity": (cart_total, (45000, 45000), (15000, 15000)),
    "stock-not-reduced": (stock_after_order, 97, 100),
    "order-visible-to-others": (other_users_order, 404, 200),
}


def test_every_bug_has_a_probe():
    assert PROBES.keys() == BUGS.keys()


@pytest.mark.parametrize("probe_id", PROBES)
@pytest.mark.parametrize("active", [(), *[(b,) for b in BUGS], tuple(BUGS)], ids="+".join)
def test_bug_changes_only_its_own_behavior(active, probe_id):
    probe, normal, buggy = PROBES[probe_id]
    with TestClient(create_app(active)) as client:
        assert probe(client) == (buggy if probe_id in active else normal)


def test_spec_does_not_reveal_bugs():
    assert create_app(BUGS).openapi() == create_app().openapi()


def test_unknown_bug_is_rejected():
    with pytest.raises(ValueError):
        create_app(["no-such-bug"])
