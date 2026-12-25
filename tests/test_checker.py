import pytest

from agent.cases import Case, parse_cases, strip_fence
from agent.checker import check_code, clean_code, keep_functions
from agent.spec import Endpoint, load_endpoints
from shop_api.export_openapi import OUTPUT

ENDPOINT = Endpoint("get_product", "get", "/products/{product_id}", "", frozenset({200, 404}), {})
CASE = Case("get_product_01", "조회", "normal", "1번 조회", 200)
GOOD = """
def test_get_product_01(client):
    r = client.get("/products/1")
    assert r.status_code == 200
    assert r.json()["id"] == 1
"""


def problems(code, case=CASE, endpoint=ENDPOINT):
    return " / ".join(check_code(code, [case], endpoint).messages())


# --- 명세 ---


def test_load_endpoints_resolves_refs():
    endpoints = {e.id: e for e in load_endpoints(OUTPUT)}
    assert len(endpoints) == 9
    signup = endpoints["signup"]
    assert signup.label == "POST /auth/signup"
    assert signup.statuses == {201, 409, 422}
    schema = signup.detail["requestBody"]["content"]["application/json"]["schema"]
    assert schema["properties"]["password"]["minLength"] == 8


# --- TC 답변 ---


def test_parse_cases_keeps_valid_and_reports_the_rest():
    text = """설명입니다.
```json
[{"title": "정상", "kind": "normal", "steps": "조회", "expected_status": 200},
 {"title": "명세에 없는 코드", "kind": "error", "steps": "조회", "expected_status": 418},
 {"title": "종류 오류", "kind": "etc", "steps": "조회", "expected_status": 200}]
```"""
    cases, bad = parse_cases(text, ENDPOINT)
    assert [c.id for c in cases] == ["get_product_01"]
    assert len(bad) == 2
    assert "418" in bad[0]
    assert "kind" in bad[1]


@pytest.mark.parametrize("text", ["죄송합니다", "[]", "{}", "[1]"])
def test_parse_cases_rejects_unusable_answers(text):
    cases, bad = parse_cases(text, ENDPOINT)
    assert cases == []
    assert bad


@pytest.mark.parametrize("text", ["x = 1", "```python\nx = 1\n```", "답:\n```\nx = 1\n```\n끝"])
def test_strip_fence(text):
    assert strip_fence(text) == "x = 1"


# --- 코드 검사 ---


@pytest.mark.parametrize(
    "code",
    [
        GOOD,
        # f-string 주소, 변수에 담은 본문, and로 묶은 확인
        """
def test_get_product_01(client):
    pid = 1
    r = client.get(f"/products/{pid}")
    body = r.json()
    price = body["price"]
    assert r.status_code == 200 and price > 0
""",
        """
import uuid
def helper():
    return uuid.uuid4().hex
def test_get_product_01(client, new_user):
    r = client.get("/products/1?x=1", headers=new_user())
    assert 200 == r.status_code
    assert "id" in r.json()
""",
    ],
)
def test_good_code_passes(code):
    assert problems(code) == ""


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        ("    assert r.status_code == 200\n", "", "상태 코드"),
        ("== 200", "== 404", "상태 코드"),
        ("== 200", "in (200, 500)", "상태 코드"),
        ("== 200", "== 200 or True", "상태 코드"),
        ('    assert r.json()["id"] == 1\n', "", "응답 필드"),
        ('assert r.json()["id"] == 1', "assert r.json()", "응답 필드"),
        ('assert r.json()["id"] == 1', "assert 1 == 1", "응답 필드"),
        ('assert r.json()["id"] == 1', 'if r.json(): assert r.json()["id"] == 1', "응답 필드"),
        ('"/products/1"', '"/products"', "호출하지 않음"),
        ('"/products/1"', '"http://example.com/products/1"', "호출하지 않음"),
        ("client.get(", "client.post(", "호출하지 않음"),
        ("(client)", "(client, tmp_path)", "인자는"),
        ("test_get_product_01", "test_other", "테스트 함수가 없음"),
        ('/1")', '/1", headers=new_user())', "함수 인자로 받지 않음"),
        ("def ", "@skip\ndef ", "데코레이터"),
        ("def ", "def (", "문법 오류"),
        ("    assert", "    return\n    assert", "return"),
    ],
)
def test_weak_code_is_reported(old, new, reason):
    assert reason in problems(GOOD.replace(old, new, 1))


@pytest.mark.parametrize(
    "line",
    [
        "import os",
        "import httpx",
        "from uuid import os",
        "import uuid; uuid.os.system('x')",
        "import uuid as u; u.os.system('x')",
        "import uuid; m = uuid",
        "import pytest; pytest.skip('x')",
        "x = open('x')",
        "x = __import__('os')",
        "x = ().__class__",
        "client.base_url = 'http://example.com'",
        "client.request('GET', 'http://example.com')",
        "while True: pass",
        "try: pass\n    except Exception: pass",
    ],
)
def test_forbidden_code_is_rejected(line):
    code = GOOD.replace("    r = ", f"    {line}\n    r = ", 1)
    assert check_code(code, [CASE], ENDPOINT).file_problems


def test_code_outside_functions_is_rejected():
    assert "함수 밖" in problems(GOOD + "\nprint('x')\n")


def test_204_needs_no_body_check():
    endpoint = Endpoint("remove", "delete", "/items/{id}", "", frozenset({204}), {})
    case = Case("remove_01", "삭제", "normal", "삭제", 204)
    code = """
def test_remove_01(client):
    r = client.delete("/items/1")
    assert r.status_code == 204
"""
    assert problems(code, case, endpoint) == ""


def test_keep_functions_drops_only_rejected_tests():
    other = GOOD.replace("_01", "_02")
    code = keep_functions("import json\n" + GOOD + other, [CASE])
    assert "import json" in code
    assert "test_get_product_01" in code
    assert "test_get_product_02" not in code


# --- 이미 제공하는 것을 다시 만든 코드 정리 ---

REDEFINED = """
import pytest
from httpx import Client

@pytest.fixture
def new_user(client: Client):
    return lambda: {}

def test_get_product_01(client: Client) -> None:
    r = client.get("/products/1")
    assert r.status_code == 200
    assert r.json()["id"] == 1
"""


def test_clean_code_removes_only_redefinitions():
    assert "허용하지 않은" in problems(REDEFINED)
    cleaned = clean_code(REDEFINED)
    assert problems(cleaned) == ""
    assert "httpx" not in cleaned
    assert "new_user" not in cleaned
    assert 'assert r.status_code == 200' in cleaned


def test_clean_code_leaves_good_or_broken_code_alone():
    assert clean_code(GOOD) == GOOD
    assert clean_code("def (") == "def ("


@pytest.mark.parametrize(
    "line", ["client = Client()", "import os; os.getcwd()", "x = Client"]
)
def test_clean_code_does_not_hide_forbidden_use(line):
    code = REDEFINED.replace("    r = ", f"    {line}\n    r = ", 1)
    assert check_code(clean_code(code), [CASE], ENDPOINT).file_problems


# --- 오류 문구 비교 ---


@pytest.mark.parametrize(
    ("check", "allowed"),
    [
        ('"detail" in r.json()', True),
        ('r.json()["detail"]', True),
        ('r.json()["detail"][0]["loc"] == ["path", "product_id"]', True),
        ('len(r.json()["detail"]) > 0', True),
        ('r.json()["detail"] == "Not found"', False),
        ('r.json() == {"detail": "Not found"}', False),
        ('"found" in r.json()["detail"]', False),
        ('r.json()["detail"][0]["msg"] == "too short"', False),
    ],
)
def test_error_text_must_not_be_guessed(check, allowed):
    case = Case("get_product_01", "없는 상품", "error", "조회", 404)
    code = GOOD.replace("== 200", "== 404").replace('r.json()["id"] == 1', check)
    assert ("오류 문구" not in problems(code, case)) == allowed


# --- 실행하면 반드시 틀리는 코드 ---


@pytest.mark.parametrize(
    ("line", "reason"),
    [
        ('client.post("/products", json={})', "명세에 없는 API 호출: POST /products"),
        ('client.get(f"/items/{1}")', "명세에 없는 API 호출: GET /items/{}"),
        ('x = "a".repeat(65)', "파이썬 문자열에 없는 기능: .repeat"),
        ('client.get("/products?page=1")', ""),
        ('client.delete(f"/cart/items/{1}")', ""),
        ('x = "a".upper()', ""),
        ('u = new_user(); x = u["email"]', "인증 헤더에 'email'"),
        ('x = new_user()["password"]', "인증 헤더에 'password'"),
        ('x = new_user("a@example.com")', "인자를 받지 않음"),
        ('u = new_user(); x = u["Authorization"]', ""),
        ('u = new_user(); u = client.get("/cart", headers=u).json(); x = u["items"]', ""),
    ],
)
def test_certain_mistakes_are_caught_before_running(line, reason):
    code = GOOD.replace("    r = ", f"    {line}\n    r = ", 1)
    code = code.replace("(client)", "(client, new_user)", 1)
    found = check_code(code, [CASE], ENDPOINT, load_endpoints(OUTPUT)).messages()
    assert (reason in " ".join(found)) if reason else found == []


def test_mistakes_in_helpers_are_caught():
    code = "def make(client):\n    client.post('/products')\n" + GOOD
    assert check_code(code, [CASE], ENDPOINT, load_endpoints(OUTPUT)).file_problems
