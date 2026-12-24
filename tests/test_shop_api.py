"""정상 버전이 명세대로 동작하는지 확인한다. 이 버전이 버그 버전의 비교 기준이 된다."""

import pytest
from fastapi.testclient import TestClient

from shop_api.app import create_app

USER = {"email": "user@example.com", "password": "password123", "name": "홍길동"}
ADDRESS = {"shipping_address": "서울시 중구 세종대로 110"}


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def auth(client, email=USER["email"]):
    assert client.post("/auth/signup", json={**USER, "email": email}).status_code == 201
    r = client.post("/auth/login", json={"email": email, "password": USER["password"]})
    assert r.status_code == 200
    assert r.json()["token_type"] == "bearer"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def add(client, headers, product_id, quantity):
    body = {"product_id": product_id, "quantity": quantity}
    return client.post("/cart/items", json=body, headers=headers)


# --- 회원가입·로그인 ---


def test_signup_returns_user_without_password(client):
    r = client.post("/auth/signup", json=USER)
    assert r.status_code == 201
    assert r.json() == {"id": 1, "email": USER["email"], "name": USER["name"]}


def test_signup_duplicate_email_ignores_case(client):
    client.post("/auth/signup", json=USER)
    r = client.post("/auth/signup", json={**USER, "email": "USER@example.com"})
    assert r.status_code == 409


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"password": "a" * 7}, 422),
        ({"password": "a" * 8}, 201),
        ({"password": "a" * 64}, 201),
        ({"password": "a" * 65}, 422),
        ({"name": ""}, 422),
        ({"name": "가" * 30}, 201),
        ({"name": "가" * 31}, 422),
        ({"email": "not-an-email"}, 422),
        ({"unknown": 1}, 422),
    ],
)
def test_signup_boundaries(client, change, status):
    assert client.post("/auth/signup", json={**USER, **change}).status_code == status


@pytest.mark.parametrize(
    "change", [{"password": "wrong-password"}, {"email": "nobody@example.com"}]
)
def test_login_failure(client, change):
    client.post("/auth/signup", json=USER)
    body = {"email": USER["email"], "password": USER["password"], **change}
    assert client.post("/auth/login", json=body).status_code == 401


# --- 상품 ---


def test_products_paging(client):
    first = client.get("/products").json()
    assert (first["total"], first["page"], first["size"]) == (12, 1, 10)
    assert [p["id"] for p in first["items"]] == list(range(1, 11))
    second = client.get("/products", params={"page": 2}).json()
    assert [p["id"] for p in second["items"]] == [11, 12]
    beyond = client.get("/products", params={"page": 3})
    assert beyond.status_code == 200
    assert beyond.json()["items"] == []


def test_products_filters_include_both_ends(client):
    params = {"min_price": 15000, "max_price": 21000}
    r = client.get("/products", params=params).json()
    assert [p["price"] for p in r["items"]] == [15000, 19000, 21000]
    r = client.get("/products", params={"q": "티셔츠"}).json()
    assert [p["id"] for p in r["items"]] == [1, 12]


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"size": 0}, 422),
        ({"size": 1}, 200),
        ({"size": 50}, 200),
        ({"size": 51}, 422),
        ({"page": 0}, 422),
        ({"min_price": -1}, 422),
        ({"min_price": 2, "max_price": 1}, 400),
        ({"min_price": 1, "max_price": 1}, 200),
    ],
)
def test_products_parameters(client, params, status):
    assert client.get("/products", params=params).status_code == status


def test_product_detail(client):
    r = client.get("/products/1")
    assert r.status_code == 200
    assert r.json() == {"id": 1, "name": "기본 티셔츠", "price": 15000, "stock": 100}
    assert client.get("/products/999").status_code == 404
    assert client.get("/products/0").status_code == 422
    assert client.get("/products/abc").status_code == 422


# --- 장바구니 ---


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "/cart", None),
        ("POST", "/cart/items", {"product_id": 1, "quantity": 1}),
        ("DELETE", "/cart/items/1", None),
        ("POST", "/orders", ADDRESS),
        ("GET", "/orders/1", None),
    ],
)
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_login_required(client, method, path, body, headers):
    r = client.request(method, path, json=body, headers=headers)
    assert r.status_code == 401
    assert r.json()["detail"]


def test_cart_adds_up_and_removes(client):
    h = auth(client)
    assert client.get("/cart", headers=h).json() == {"items": [], "total_price": 0}
    add(client, h, 1, 2)
    add(client, h, 5, 1)
    r = add(client, h, 1, 1)
    assert r.status_code == 201
    assert [(x["product_id"], x["quantity"], x["line_total"]) for x in r.json()["items"]] == [
        (1, 3, 45000),
        (5, 1, 9000),
    ]
    assert r.json()["total_price"] == 54000
    assert client.get("/cart", headers=h).json() == r.json()

    assert client.delete("/cart/items/1", headers=h).status_code == 204
    assert client.get("/cart", headers=h).json()["total_price"] == 9000
    assert client.delete("/cart/items/1", headers=h).status_code == 404


@pytest.mark.parametrize(
    ("product_id", "quantity", "status"),
    [
        (5, 0, 422),
        (5, 99, 201),
        (5, 100, 422),
        (5, "1", 422),
        (999, 1, 404),
        (6, 5, 201),  # 재고 5개
        (6, 6, 409),
        (8, 1, 409),  # 품절
    ],
)
def test_cart_boundaries(client, product_id, quantity, status):
    assert add(client, auth(client), product_id, quantity).status_code == status


def test_cart_stock_check_counts_items_already_in_cart(client):
    h = auth(client)
    assert add(client, h, 6, 3).status_code == 201
    assert add(client, h, 6, 3).status_code == 409
    assert client.get("/cart", headers=h).json()["items"][0]["quantity"] == 3


# --- 주문 ---


def test_order_reduces_stock_and_empties_cart(client):
    h = auth(client)
    add(client, h, 1, 2)
    add(client, h, 6, 5)
    r = client.post("/orders", json=ADDRESS, headers=h)
    assert r.status_code == 201
    order = r.json()
    assert order["total_price"] == 2 * 15000 + 5 * 19000
    assert order["shipping_address"] == ADDRESS["shipping_address"]
    assert client.get("/products/1").json()["stock"] == 98
    assert client.get("/products/6").json()["stock"] == 0
    assert client.get("/cart", headers=h).json()["items"] == []
    assert client.get(f"/orders/{order['id']}", headers=h).json() == order


def test_order_empty_cart(client):
    r = client.post("/orders", json=ADDRESS, headers=auth(client))
    assert r.status_code == 400


@pytest.mark.parametrize(("length", "status"), [(4, 422), (5, 201), (200, 201), (201, 422)])
def test_order_address_boundaries(client, length, status):
    h = auth(client)
    add(client, h, 1, 1)
    r = client.post("/orders", json={"shipping_address": "가" * length}, headers=h)
    assert r.status_code == status


def test_order_out_of_stock_changes_nothing(client):
    a, b = auth(client, "a@example.com"), auth(client, "b@example.com")
    add(client, a, 1, 1)
    add(client, a, 7, 1)  # 재고 1개를 두 사람이 담는다
    add(client, b, 7, 1)
    assert client.post("/orders", json=ADDRESS, headers=b).status_code == 201
    before = client.get("/cart", headers=a).json()
    assert client.post("/orders", json=ADDRESS, headers=a).status_code == 409
    assert client.get("/cart", headers=a).json() == before
    assert client.get("/products/1").json()["stock"] == 100


def test_order_of_another_user_is_hidden(client):
    a, b = auth(client, "a@example.com"), auth(client, "b@example.com")
    add(client, a, 1, 1)
    order_id = client.post("/orders", json=ADDRESS, headers=a).json()["id"]
    assert client.get(f"/orders/{order_id}", headers=b).status_code == 404


def test_reset_restores_initial_state(client):
    h = auth(client)
    add(client, h, 1, 2)
    client.post("/orders", json=ADDRESS, headers=h)
    assert client.post("/__reset").status_code == 204
    assert client.get("/products/1").json()["stock"] == 100
    assert client.get("/cart", headers=h).status_code == 401
    assert client.post("/auth/signup", json=USER).json()["id"] == 1
