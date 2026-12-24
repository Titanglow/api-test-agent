"""LLM에 보내는 지시문.

모든 엔드포인트에 똑같은 내용(전체 명세, 규칙, 예시)을 앞에 두고 대상을 맨 뒤에 둔다.
Ollama는 앞부분이 같으면 다시 읽지 않으므로 CPU에서 시간이 크게 줄고,
작은 모델은 뒤에 나온 내용을 더 잘 따른다.

예시는 테스트 대상과 관계없는 메모 API로 적는다. 쇼핑몰의 정답을 알려 주지 않기 위해서다.
"""

import json

from .cases import MAX_CASES, Case
from .spec import Endpoint, describe

CASES_RULES = f"""당신은 API 테스트 설계자입니다. 명세만 보고 테스트케이스(TC)를 만듭니다.

[규칙]
- 맨 아래 [대상] API 하나만 확인합니다. 다른 API는 준비나 확인에만 씁니다.
- 서로 다른 것을 확인하는 TC를 3~{MAX_CASES}개 만듭니다. 개수를 채우려고 비슷한 TC를 넣지 않습니다.
- normal: 올바른 요청. 설명에 적힌 계산, 상태 변화도 확인합니다.
- boundary: 최소·최대·길이 제한과 정확히 같은 값, 그리고 바로 바깥 값.
- error: 명세의 오류 응답마다 그 상황을 실제로 만드는 요청.
- expected_status는 [대상]이 돌려주는 상태 코드입니다. 명세에 없는 동작이나 오류 문구는 추측하지 않습니다.
- title과 steps는 한국어로 짧게 씁니다. steps에는 준비, 보낼 값, 확인할 필드를 적습니다.

[답변 형식] JSON만 답합니다.
{{"cases": [{{"title": "제목 최대 길이", "kind": "boundary", "steps": "title을 20자로 보내고 응답의 title이 같은지 확인", "expected_status": 201}}]}}
"""

CODE_RULES = """당신은 pytest 작성자입니다. TC마다 테스트 함수를 하나씩 작성합니다.

[규칙]
- client와 new_user는 이미 만들어져 있습니다. import하거나 정의하지 말고 함수 인자로 받기만 합니다.
- client.get/post/put/patch/delete에 "/"로 시작하는 경로를 넘깁니다.
- new_user()는 새 사용자로 가입하고 로그인한 뒤 인증 헤더(dict)를 돌려줍니다. headers=에 그대로 넘깁니다.
  같은 사용자로 계속 요청하려면 변수에 담아 씁니다. 다시 부르면 다른 사용자가 됩니다.
- 테스트마다 서버가 처음 상태로 돌아갑니다. 필요한 데이터는 테스트 안에서 만듭니다.
- 함수마다 r.status_code == 기대값과 r.json()의 필드를 모두 assert합니다. 204는 본문이 없어 상태 코드만 확인합니다.
- 오류 응답은 "detail"이 있는지만 확인합니다. 오류 문구는 명세에 없으므로 비교하지 않습니다.
- 상품 이름이나 가격처럼 명세에 없는 값은 추측하지 말고, 먼저 조회한 값과 비교합니다.
- try, while, class, 데코레이터는 쓰지 않습니다. import는 꼭 필요할 때 json, re, uuid만 씁니다.
- Python 코드만 답합니다.

[예시] 메모 API의 테스트 코드
def test_create_note_01(client, new_user):
    r = client.post("/notes", json={"title": "a" * 20}, headers=new_user())
    assert r.status_code == 201
    assert r.json()["title"] == "a" * 20


def test_create_note_02(client, new_user):
    r = client.post("/notes", json={"title": ""}, headers=new_user())
    assert r.status_code == 422
    assert "detail" in r.json()


def test_create_note_03(client):
    r = client.post("/notes", json={"title": "메모"})
    assert r.status_code == 401
    assert "detail" in r.json()


def test_create_note_04(client, new_user):
    headers = new_user()
    before = client.get("/notes/count", headers=headers).json()["count"]
    r = client.post("/notes", json={"title": "메모"}, headers=headers)
    assert r.status_code == 201
    after = client.get("/notes/count", headers=headers).json()["count"]
    assert after == before + 1
    assert r.json()["title"] == "메모"
"""


def _all(endpoints: list[Endpoint]) -> str:
    return "\n\n".join(describe(e, brief=True) for e in endpoints)


def _case_list(cases: list[Case]) -> str:
    rows = [
        {
            "function": c.function,
            "title": c.title,
            "steps": c.steps,
            "expected_status": c.expected_status,
        }
        for c in cases
    ]
    return json.dumps(rows, ensure_ascii=False, indent=1)


def cases_prompt(endpoint: Endpoint, endpoints: list[Endpoint]) -> str:
    return f"""{CASES_RULES}
[전체 API]
{_all(endpoints)}

[대상]
{describe(endpoint)}

{endpoint.label}의 TC를 JSON으로 답하세요.
"""


def code_prompt(
    endpoint: Endpoint,
    endpoints: list[Endpoint],
    cases: list[Case],
    previous: str = "",
    problems: list[str] | None = None,
) -> str:
    text = f"""{CODE_RULES}
[전체 API]
{_all(endpoints)}

[대상]
{describe(endpoint)}

[TC]
{_case_list(cases)}
"""
    if problems:
        listed = "\n".join(f"- {p}" for p in problems)
        text += f"\n[이전 코드]\n{previous}\n[이전 코드에서 반드시 고칠 점]\n{listed}\n"
    names = ", ".join(c.function for c in cases)
    return text + f"\n함수 {names}를 모두 담은 Python 코드를 답하세요.\n"


def explain_prompt(endpoint: Endpoint, case: Case, code: str, message: str) -> str:
    return f"""테스트가 실패했습니다. 원인으로 보이는 점을 한국어 두 문장 이내로 설명하세요.
서버가 명세를 어긴 것인지, 테스트가 잘못된 것인지 구분하고, 확실하지 않으면 그렇다고 쓰세요.
"assert A == B"에서 r.status_code나 r.json()에서 온 쪽이 실제 응답이고, 다른 쪽이 기대값입니다.

[명세]
{describe(endpoint)}

[테스트케이스]
{case.title}: {case.steps} (기대 상태 코드 {case.expected_status})

[테스트 코드]
{code}

[실패 내용]
{message}
"""
