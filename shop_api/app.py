"""가짜 쇼핑몰 API. 기본은 정상 버전이고, bugs로 넘긴 버그만 켜진다(bugs.py 참고).

핸들러는 모두 async이고 중간에 await가 없어, 요청 하나가 끝날 때까지
다른 요청이 저장소를 바꾸지 못한다(재고 확인과 차감 사이에 끼어들 수 없다).
"""

from collections.abc import Iterable
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .bugs import BUGS
from .models import (
    CartItemRequest,
    CartResponse,
    ErrorResponse,
    LineItem,
    LoginRequest,
    OrderRequest,
    OrderResponse,
    Product,
    ProductListResponse,
    SignupRequest,
    TokenResponse,
    UserResponse,
)
from .store import Order, Store, User

bearer = HTTPBearer(auto_error=False, description="POST /auth/login으로 받은 토큰")


def errors(**descriptions: str) -> dict[int | str, dict[str, Any]]:
    """errors(e404="...") 형태로 오류 응답을 명세에 적는다."""
    return {
        int(key[1:]): {"model": ErrorResponse, "description": text}
        for key, text in descriptions.items()
    }


UNAUTHORIZED = "토큰이 없거나 유효하지 않음"


def create_app(bugs: Iterable[str] = ()) -> FastAPI:
    active = frozenset(bugs)
    if unknown := active - BUGS.keys():
        raise ValueError(f"없는 버그 이름: {sorted(unknown)}")

    app = FastAPI(
        title="가짜 쇼핑몰 API",
        version="1.0.0",
        description="API 테스트 에이전트의 테스트 대상. 데이터는 메모리에만 있고 "
        "서버를 다시 켜면 초기화된다.",
        generate_unique_id_function=lambda route: route.name,
    )
    store = Store()

    async def current_user(
        request: Request,
        cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> User:
        user = store.tokens.get(cred.credentials) if cred else None
        open_cart = "cart-open-without-login" in active and request.url.path == "/cart"
        if cred is None and open_cart:
            return User(id=0, email="", name="", salt=b"", password_hash=b"")
        if user is None:
            raise HTTPException(
                401, "로그인이 필요합니다", headers={"WWW-Authenticate": "Bearer"}
            )
        return user

    CurrentUser = Annotated[User, Depends(current_user)]

    def cart_lines(user: User) -> list[LineItem]:
        lines = []
        for product_id, quantity in user.cart.items():
            product = store.products[product_id]
            lines.append(
                LineItem(
                    product_id=product_id,
                    name=product.name,
                    unit_price=product.price,
                    quantity=quantity,
                    line_total=product.price * quantity,
                )
            )
        return lines

    def cart_response(user: User) -> CartResponse:
        lines = cart_lines(user)
        total = sum(x.line_total for x in lines)
        if "cart-total-ignores-quantity" in active:
            total = sum(x.unit_price for x in lines)
        return CartResponse(items=lines, total_price=total)

    @app.post(
        "/auth/signup",
        status_code=201,
        tags=["auth"],
        summary="회원가입",
        responses=errors(e409="이미 가입된 이메일"),
    )
    async def signup(body: SignupRequest) -> UserResponse:
        if "min-password-rejected" in active and len(body.password) == 8:
            raise HTTPException(422, "비밀번호가 너무 짧습니다")
        email = body.email.lower()
        if email in store.users:
            if "duplicate-signup" in active:
                user = store.users[email]
                return UserResponse(id=user.id, email=user.email, name=user.name)
            raise HTTPException(409, "이미 가입된 이메일입니다")
        user = store.add_user(email, body.password, body.name)
        return UserResponse(id=user.id, email=user.email, name=user.name)

    @app.post(
        "/auth/login",
        tags=["auth"],
        summary="로그인",
        responses=errors(e401="이메일 또는 비밀번호가 틀림"),
    )
    async def login(body: LoginRequest) -> TokenResponse:
        token = store.login(
            body.email.lower(),
            body.password,
            check_password="wrong-password-accepted" not in active,
        )
        if token is None:
            raise HTTPException(401, "이메일 또는 비밀번호가 올바르지 않습니다")
        return TokenResponse(access_token=token, token_type="bearer")

    @app.get(
        "/products",
        tags=["products"],
        summary="상품 목록 조회",
        description="id 오름차순으로 돌려준다. 범위를 넘는 page는 빈 items와 200을 돌려준다.",
        responses=errors(e400="min_price가 max_price보다 큼"),
    )
    async def list_products(
        q: Annotated[
            str | None, Query(max_length=50, description="상품명에 포함된 글자")
        ] = None,
        min_price: Annotated[int | None, Query(ge=0, description="이 값 이상")] = None,
        max_price: Annotated[int | None, Query(ge=0, description="이 값 이하")] = None,
        page: Annotated[int, Query(ge=1)] = 1,
        size: Annotated[int, Query(ge=1, le=50)] = 10,
    ) -> ProductListResponse:
        if (
            min_price is not None
            and max_price is not None
            and min_price > max_price
            and "price-range-not-checked" not in active
        ):
            raise HTTPException(400, "min_price는 max_price보다 클 수 없습니다")
        found = [
            p
            for p in store.products.values()
            if (q is None or q in p.name)
            and (min_price is None or p.price >= min_price)
            and (max_price is None or p.price <= max_price)
        ]
        if "max-price-exclusive" in active and max_price is not None:
            found = [p for p in found if p.price != max_price]
        start = (page - 1) * size
        items = found[start : start + size]
        total = len(items if "total-counts-page-only" in active else found)
        return ProductListResponse(items=items, total=total, page=page, size=size)

    @app.get(
        "/products/{product_id}",
        tags=["products"],
        summary="상품 상세 조회",
        responses=errors(e404="없는 상품"),
    )
    async def get_product(product_id: Annotated[int, Path(ge=1)]) -> Product:
        product = store.products.get(product_id)
        if product is None:
            raise HTTPException(404, "상품을 찾을 수 없습니다")
        return product

    @app.get(
        "/cart",
        tags=["cart"],
        summary="내 장바구니 조회",
        responses=errors(e401=UNAUTHORIZED),
    )
    async def get_cart(user: CurrentUser) -> CartResponse:
        return cart_response(user)

    @app.post(
        "/cart/items",
        status_code=201,
        tags=["cart"],
        summary="장바구니에 상품 추가",
        description="이미 담긴 상품이면 수량을 더한다. 재고는 주문할 때 줄어든다. "
        "갱신된 장바구니 전체를 돌려준다.",
        responses=errors(
            e401=UNAUTHORIZED,
            e404="없는 상품",
            e409="담긴 수량과 추가 수량의 합이 재고보다 많음",
        ),
    )
    async def add_cart_item(body: CartItemRequest, user: CurrentUser) -> CartResponse:
        product = store.products.get(body.product_id)
        if product is None:
            raise HTTPException(404, "상품을 찾을 수 없습니다")
        in_cart = user.cart.get(product.id, 0)
        if "cart-quantity-replaced" in active:
            in_cart = 0
        quantity = in_cart + body.quantity
        limit = product.stock - ("last-stock-rejected" in active)
        if quantity > limit:
            raise HTTPException(409, "재고가 부족합니다")
        user.cart[product.id] = quantity
        return cart_response(user)

    @app.delete(
        "/cart/items/{product_id}",
        status_code=204,
        tags=["cart"],
        summary="장바구니에서 상품 삭제",
        description="수량과 관계없이 해당 상품을 통째로 뺀다.",
        responses=errors(e401=UNAUTHORIZED, e404="장바구니에 없는 상품"),
    )
    async def remove_cart_item(
        product_id: Annotated[int, Path(ge=1)], user: CurrentUser
    ) -> None:
        removed = user.cart.pop(product_id, None)
        if removed is None and "missing-cart-item-deleted" not in active:
            raise HTTPException(404, "장바구니에 없는 상품입니다")

    @app.post(
        "/orders",
        status_code=201,
        tags=["orders"],
        summary="장바구니 주문",
        description="장바구니 전체를 주문한다. 성공하면 재고가 줄고 장바구니가 비워진다. "
        "실패하면 재고와 장바구니는 그대로다.",
        responses=errors(
            e400="장바구니가 비어 있음",
            e401=UNAUTHORIZED,
            e409="주문 시점에 재고가 부족함",
        ),
    )
    async def create_order(body: OrderRequest, user: CurrentUser) -> OrderResponse:
        lines = cart_lines(user)
        if not lines:
            raise HTTPException(400, "장바구니가 비어 있습니다")
        if any(x.quantity > store.products[x.product_id].stock for x in lines):
            raise HTTPException(409, "재고가 부족합니다")
        if "stock-not-reduced" not in active:
            for x in lines:
                store.products[x.product_id].stock -= x.quantity
        counted = lines[:1] if "order-total-first-item-only" in active else lines
        order = OrderResponse(
            id=len(store.orders) + 1,
            items=lines,
            total_price=sum(x.line_total for x in counted),
            shipping_address=body.shipping_address,
        )
        store.orders[order.id] = Order(user_id=user.id, data=order)
        if "cart-not-cleared" not in active:
            user.cart.clear()
        return order

    @app.get(
        "/orders/{order_id}",
        tags=["orders"],
        summary="내 주문 조회",
        responses=errors(e401=UNAUTHORIZED, e404="없는 주문이거나 다른 사람의 주문"),
    )
    async def get_order(
        order_id: Annotated[int, Path(ge=1)], user: CurrentUser
    ) -> OrderResponse:
        order = store.orders.get(order_id)
        visible = order is not None and (
            order.user_id == user.id or "order-visible-to-others" in active
        )
        if not visible:
            raise HTTPException(404, "주문을 찾을 수 없습니다")
        return order.data

    @app.post("/__reset", status_code=204, include_in_schema=False)
    async def reset() -> None:
        """테스트마다 같은 상태에서 시작하도록 초기화한다. 명세에는 없다."""
        store.reset()

    return app
