"""요청·응답 모델. 여기 적힌 제약과 설명이 그대로 openapi.json에 실린다."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Email = Annotated[
    str,
    Field(
        max_length=254,
        pattern=r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$",
        description="이메일. 대소문자를 구분하지 않으며 소문자로 저장한다.",
        examples=["user@example.com"],
    ),
]


class RequestModel(BaseModel):
    """요청 본문 공통 설정: 명세에 없는 필드와 타입이 다른 값은 422로 거절한다."""

    model_config = ConfigDict(extra="forbid", strict=True)


class SignupRequest(RequestModel):
    email: Email
    password: str = Field(min_length=8, max_length=64, examples=["password123"])
    name: str = Field(min_length=1, max_length=30, examples=["홍길동"])


class LoginRequest(RequestModel):
    email: Email
    password: str = Field(min_length=1, max_length=64, examples=["password123"])


class CartItemRequest(RequestModel):
    product_id: int = Field(ge=1, examples=[1])
    quantity: int = Field(ge=1, le=99, description="추가할 수량", examples=[2])


class OrderRequest(RequestModel):
    shipping_address: str = Field(
        min_length=5, max_length=200, examples=["서울시 중구 세종대로 110"]
    )


class UserResponse(BaseModel):
    id: int
    email: str
    name: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = Field(description="항상 bearer", examples=["bearer"])


class Product(BaseModel):
    id: int
    name: str
    price: int = Field(ge=0, description="판매가(원)")
    stock: int = Field(ge=0, description="남은 재고")


class ProductListResponse(BaseModel):
    items: list[Product]
    total: int = Field(description="조건에 맞는 전체 상품 수(페이지와 무관)")
    page: int
    size: int


class LineItem(BaseModel):
    product_id: int
    name: str
    unit_price: int
    quantity: int
    line_total: int = Field(description="unit_price × quantity")


class CartResponse(BaseModel):
    items: list[LineItem]
    total_price: int = Field(description="모든 line_total의 합")


class OrderResponse(BaseModel):
    id: int
    items: list[LineItem]
    total_price: int = Field(description="모든 line_total의 합")
    shipping_address: str


class ErrorResponse(BaseModel):
    detail: str
