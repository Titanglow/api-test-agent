"""일부러 심은 버그 목록. 발견율을 채점할 때 정답표로 쓴다.

에이전트에는 이 파일의 내용을 넘기지 않는다. 버그를 켜도 openapi.json은 같다.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Bug:
    id: str
    kind: str
    endpoint: str
    expected: str
    actual: str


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
    ]
}
