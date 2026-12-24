"""메모리 저장소. 앱을 새로 만들 때마다 초기 상태로 시작한다."""

import hashlib
import secrets
from dataclasses import dataclass, field

from .models import OrderResponse, Product


@dataclass
class User:
    id: int
    email: str
    name: str
    salt: bytes
    password_hash: bytes
    cart: dict[int, int] = field(default_factory=dict)  # product_id -> 수량


@dataclass
class Order:
    user_id: int
    data: OrderResponse


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)


def _initial_products() -> dict[int, Product]:
    rows = [
        ("기본 티셔츠", 15000, 100),
        ("후드 집업", 45000, 30),
        ("청바지", 39000, 50),
        ("운동화", 89000, 20),
        ("양말 3켤레", 9000, 200),
        ("야구 모자", 19000, 5),
        ("가죽 벨트", 25000, 1),
        ("겨울 코트", 159000, 0),  # 품절 상품
        ("에코백", 12000, 80),
        ("머플러", 22000, 40),
        ("장갑", 14000, 60),
        ("긴팔 티셔츠", 21000, 70),
    ]
    return {
        i: Product(id=i, name=name, price=price, stock=stock)
        for i, (name, price, stock) in enumerate(rows, start=1)
    }


class Store:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.products = _initial_products()
        self.users: dict[str, User] = {}  # email -> User
        self.tokens: dict[str, User] = {}
        self.orders: dict[int, Order] = {}

    def add_user(self, email: str, password: str, name: str) -> User:
        salt = secrets.token_bytes(16)
        user = User(len(self.users) + 1, email, name, salt, _hash(password, salt))
        self.users[email] = user
        return user

    def login(
        self, email: str, password: str, check_password: bool = True
    ) -> str | None:
        """성공하면 새 토큰을, 실패하면 None을 돌려준다."""
        user = self.users.get(email)
        if user is None:
            return None
        correct = secrets.compare_digest(user.password_hash, _hash(password, user.salt))
        if not correct and check_password:
            return None
        token = secrets.token_urlsafe(24)
        self.tokens[token] = user
        return token
