"""LLM에 보내는 지시문.

모든 엔드포인트에 똑같은 내용(전체 명세, 규칙, 예시)을 앞에 두고 대상을 맨 뒤에 둔다.
Ollama는 앞부분이 같으면 다시 읽지 않으므로 CPU에서 시간이 크게 줄고,
작은 모델은 뒤에 나온 내용을 더 잘 따른다.

예시는 테스트 대상과 관계없는 메모 API로 적는다. 쇼핑몰의 정답을 알려 주지 않기 위해서다.
"""

import json

from .cases import MAX_CASES, Case
from .spec import Endpoint, checklist, describe

CASES_RULES = f"""당신은 API 테스트 설계자입니다. 명세만 보고 테스트케이스(TC)를 만듭니다.

[규칙]
- 맨 아래 [대상] API 하나만 확인합니다. 다른 API는 준비나 확인에만 씁니다.
- 맨 아래 [확인할 항목]마다 TC를 하나씩 만듭니다. 최대 {MAX_CASES}개입니다. 항목에 없는 TC는 넣지 않습니다.
- normal: 올바른 요청. 설명에 적힌 계산, 상태 변화도 확인합니다.
- boundary: 제한과 정확히 같은 값이 되는지, 또는 바로 바깥 값이 거절되는지. 입력값 제한을 어기면 422입니다.
- "이상", "이하"처럼 범위를 고르는 값은 실제 데이터와 정확히 같은 값을 넣어 그 데이터가 포함되는지 확인합니다.
- error: 명세의 오류 응답마다 그 상황을 실제로 만드는 요청.
- expected_status는 [대상]이 돌려주는 상태 코드입니다. 명세에 없는 동작이나 오류 문구는 추측하지 않습니다.
- title과 steps는 한국어로 짧게 씁니다. steps에는 준비(먼저 부를 API), 보낼 값, 확인할 필드를 적습니다.
- 긴 값은 직접 쓰지 말고 "65자"처럼 길이로 적습니다.

[답변 형식] JSON만 답합니다.
{{"cases": [{{"title": "제목 최대 길이", "kind": "boundary", "steps": "title을 20자로 보내고 응답의 title이 같은지 확인", "expected_status": 201}}]}}
"""

CODE_RULES = """당신은 pytest 작성자입니다. TC마다 테스트 함수를 하나씩 작성합니다.

[규칙]
- client와 new_user는 이미 만들어져 있습니다. import하거나 정의하지 말고 함수 인자로 받기만 합니다.
- client.get/post/put/patch/delete에 "/"로 시작하는 경로를 넘깁니다.
- new_user()는 새 사용자로 가입하고 로그인한 뒤 인증 헤더(dict)를 돌려줍니다. headers=에 그대로 넘깁니다.
  이 헤더에는 이메일, 비밀번호, id가 없습니다. 그런 값이 필요하면 new_user()를 쓰지 말고, 직접 정한 값으로 가입 API를 먼저 부른 뒤 그 값을 씁니다.
  같은 사용자로 계속 요청하려면 변수에 담아 씁니다. 다시 부르면 다른 사용자가 됩니다.
- [전체 API]에 있는 메서드와 주소만 부릅니다. 만드는 API가 없는 데이터는 서버에 이미 있으니, 목록을 조회해 골라 씁니다.
- 검색 조건이나 범위에 넣을 값은 지어내지 않습니다. 조건 없이 먼저 조회해 실제 항목을 하나 고르고, 그 항목의 값을 조건에 넣은 뒤 결과에 그 항목이 있는지 확인합니다. 결과가 비어 있으면 아무것도 확인하지 못한 것입니다.
- "다른 사람의 것"인 상황은 한 사용자가 실제로 만든 데이터의 id를 다른 new_user()로 요청해 만듭니다. 없는 id로 대신하지 않습니다.
- "이미 있음", "중복"인 상황은 같은 요청을 먼저 한 번 보내서 만듭니다.
- 파이썬 문법만 씁니다. 긴 글자는 "a" * 65처럼 만듭니다.
- 로그인하지 않은 상황은 headers를 넘기지 않습니다.
- 테스트마다 서버가 처음 상태로 돌아가 사용자가 만든 데이터가 하나도 없습니다. 대상 API를 부르기 전에 필요한 데이터를 다른 API로 먼저 만듭니다.
- 계산 결과는 응답에 있는 다른 필드로 계산해 비교합니다. 상태 변화는 호출 전과 후에 조회한 값을 비교합니다.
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


def test_list_notes_01(client, new_user):
    headers = new_user()
    client.post("/notes", json={"title": "메모"}, headers=headers)
    note = client.get("/notes", headers=headers).json()["notes"][0]
    r = client.get("/notes", params={"written_after": note["written_at"]}, headers=headers)
    assert r.status_code == 200
    assert note["id"] in [n["id"] for n in r.json()["notes"]]


def test_delete_note_01(client, new_user):
    owner = new_user()
    note = client.post("/notes", json={"title": "메모"}, headers=owner).json()
    r = client.delete(f"/notes/{note['id']}", headers=new_user())
    assert r.status_code == 403
    assert "detail" in r.json()
"""


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {x}" for x in items)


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

[확인할 항목]
{_bullets(checklist(endpoint))}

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
        listed = _bullets(problems)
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
