"""일부러 심은 버그 목록. 발견율을 채점할 때 정답표로 쓴다.

에이전트에는 이 파일의 내용을 넘기지 않는다. 버그를 켜도 openapi.json은 같다.

버그는 두 묶음이다.
- 기본(BASIC): 결과를 보면서 지시문을 고칠 때 쓴 버그. 수치가 좋게 나올 수 있다.
- 검증(HOLDOUT): 지시문을 고친 뒤에 심은 버그. 이 결과를 보고 지시문을 고치면
  더는 검증용이 아니므로 새로 심어야 한다.
"""

from dataclasses import dataclass


BASIC = "기본"
HOLDOUT = "검증"


@dataclass(frozen=True)
class Bug:
    id: str
    kind: str
    endpoint: str
    expected: str
    actual: str
    group: str = BASIC


BUGS = {
    bug.id: bug
    for bug in [
        Bug(
            id="duplicate-signup",
            kind="오류 처리",
            endpoint="POST /auth/signup",
            expected="이미 가입된 이메일이면 409",
            actual="기존 회원 정보와 함께 201",
        ),
        Bug(
            id="max-price-exclusive",
            kind="경계값",
            endpoint="GET /products",
            expected="가격이 max_price와 같은 상품도 포함",
            actual="가격이 max_price와 같은 상품이 빠짐",
        ),
        Bug(
            id="cart-total-ignores-quantity",
            kind="계산",
            endpoint="GET /cart, POST /cart/items",
            expected="total_price는 모든 line_total의 합",
            actual="total_price가 수량을 무시하고 unit_price만 더함",
        ),
        Bug(
            id="stock-not-reduced",
            kind="상태 변경",
            endpoint="POST /orders",
            expected="주문에 성공하면 재고가 주문 수량만큼 감소",
            actual="주문에 성공해도 재고가 그대로",
        ),
        Bug(
            id="order-visible-to-others",
            kind="권한",
            endpoint="GET /orders/{order_id}",
            expected="다른 사람의 주문이면 404",
            actual="다른 사람의 주문이 200으로 조회됨",
        ),
        Bug(
            id="price-range-not-checked",
            kind="오류 처리",
            endpoint="GET /products",
            expected="min_price가 max_price보다 크면 400",
            actual="빈 목록과 함께 200",
        ),
        Bug(
            id="last-stock-rejected",
            kind="경계값",
            endpoint="POST /cart/items",
            expected="재고와 똑같은 수량까지 담을 수 있음",
            actual="재고와 똑같은 수량이면 409",
        ),
        Bug(
            id="total-counts-page-only",
            kind="계산",
            endpoint="GET /products",
            expected="total은 페이지와 무관하게 조건에 맞는 전체 상품 수",
            actual="total이 현재 페이지에 담긴 상품 수",
        ),
        Bug(
            id="cart-not-cleared",
            kind="상태 변경",
            endpoint="POST /orders",
            expected="주문에 성공하면 장바구니가 비워짐",
            actual="주문에 성공해도 장바구니가 그대로",
        ),
        Bug(
            id="wrong-password-accepted",
            kind="권한",
            endpoint="POST /auth/login",
            expected="비밀번호가 틀리면 401",
            actual="가입된 이메일이면 비밀번호가 틀려도 토큰을 줌",
        ),
        Bug(
            id="missing-cart-item-deleted",
            kind="오류 처리",
            endpoint="DELETE /cart/items/{product_id}",
            expected="장바구니에 없는 상품이면 404",
            actual="아무것도 빼지 않고 204",
            group=HOLDOUT,
        ),
        Bug(
            id="min-password-rejected",
            kind="경계값",
            endpoint="POST /auth/signup",
            expected="비밀번호는 8자부터 가능",
            actual="정확히 8자인 비밀번호가 422",
            group=HOLDOUT,
        ),
        Bug(
            id="order-total-first-item-only",
            kind="계산",
            endpoint="POST /orders",
            expected="total_price는 모든 line_total의 합",
            actual="total_price가 첫 상품의 line_total뿐",
            group=HOLDOUT,
        ),
        Bug(
            id="cart-quantity-replaced",
            kind="상태 변경",
            endpoint="POST /cart/items",
            expected="이미 담긴 상품이면 수량을 더함",
            actual="더하지 않고 새 수량으로 바꿈",
            group=HOLDOUT,
        ),
        Bug(
            id="cart-open-without-login",
            kind="권한",
            endpoint="GET /cart",
            expected="토큰이 없으면 401",
            actual="빈 장바구니와 함께 200",
            group=HOLDOUT,
        ),
    ]
}
