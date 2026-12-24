"""에이전트의 입력이 되는 명세를 확인한다."""

from shop_api.app import create_app
from shop_api.export_openapi import OUTPUT, render

EXPECTED = {
    ("post", "/auth/signup"): {"201", "409", "422"},
    ("post", "/auth/login"): {"200", "401", "422"},
    ("get", "/products"): {"200", "400", "422"},
    ("get", "/products/{product_id}"): {"200", "404", "422"},
    ("get", "/cart"): {"200", "401"},
    ("post", "/cart/items"): {"201", "401", "404", "409", "422"},
    ("delete", "/cart/items/{product_id}"): {"204", "401", "404", "422"},
    ("post", "/orders"): {"201", "400", "401", "409", "422"},
    ("get", "/orders/{order_id}"): {"200", "401", "404", "422"},
}


def test_endpoints_and_status_codes():
    actual = {
        (method, path): set(operation["responses"])
        for path, methods in create_app().openapi()["paths"].items()
        for method, operation in methods.items()
    }
    assert actual == EXPECTED


def test_saved_file_is_up_to_date():
    """실패하면 python -m shop_api.export_openapi를 다시 실행한다."""
    assert OUTPUT.read_text(encoding="utf-8") == render()
