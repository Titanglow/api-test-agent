"""LLM에 보내는 지시문."""

import json

from .cases import Case
from .spec import Endpoint


def _spec(endpoint: Endpoint) -> str:
    return f"{endpoint.label}\n{json.dumps(endpoint.detail, ensure_ascii=False)}"


def _others(endpoints: list[Endpoint], target: Endpoint) -> str:
    return "\n\n".join(_spec(e) for e in endpoints if e.id != target.id)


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
    return f"""당신은 API 테스트 설계자입니다. 아래 명세만 보고 테스트케이스를 만드세요.

[대상]
{_spec(endpoint)}

[함께 쓸 수 있는 다른 API]
{_others(endpoints, endpoint)}

[규칙]
- 정상(normal), 경계값(boundary), 오류(error)를 골고루 3~8개 만듭니다.
- 상태 코드뿐 아니라 설명에 적힌 규칙(계산, 상태 변화, 권한)도 확인합니다.
- 명세에 없는 동작은 추측하지 않습니다. expected_status는 대상의 responses에 있는 값만 씁니다.
- 아래 형식의 JSON 배열만 답합니다.
[{{"title": "제목", "kind": "normal", "steps": "무엇을 보내고 무엇을 확인하는지", "expected_status": 200}}]
"""


def code_prompt(
    endpoint: Endpoint,
    endpoints: list[Endpoint],
    cases: list[Case],
    previous: str = "",
    problems: list[str] | None = None,
) -> str:
    text = f"""당신은 pytest 작성자입니다. 테스트케이스마다 테스트 함수를 하나씩 작성하세요.

[대상]
{_spec(endpoint)}

[함께 쓸 수 있는 다른 API]
{_others(endpoints, endpoint)}

[테스트케이스]
{_case_list(cases)}

[규칙]
- 함수 이름은 function 값을 그대로 씁니다.
- 인자는 client와 new_user만 씁니다. client는 httpx.Client이고 주소는 "/"로 시작하는 경로만 씁니다.
- 로그인이 필요하면 headers=new_user()를 넘깁니다. new_user()는 부를 때마다 새 사용자를 만듭니다.
- 테스트마다 서버가 초기 상태로 돌아갑니다. 필요한 데이터는 테스트 안에서 만듭니다.
- 함수마다 assert로 상태 코드(r.status_code == 기대값)와 응답 필드(r.json()["필드"])를 모두 확인합니다. 204는 상태 코드만 확인합니다.
- import는 json, re, uuid, pytest.approx만 됩니다. try, while, class, 데코레이터는 쓰지 않습니다.
- Python 코드만 답합니다.
"""
    if problems:
        listed = "\n".join(f"- {p}" for p in problems)
        text += f"\n[이전 코드]\n{previous}\n\n[고칠 점]\n{listed}\n전체 코드를 다시 작성하세요.\n"
    return text


def explain_prompt(endpoint: Endpoint, case: Case, code: str, message: str) -> str:
    return f"""테스트가 실패했습니다. 원인으로 보이는 점을 한국어 두 문장 이내로 설명하세요.
서버가 명세를 어긴 것인지, 테스트가 잘못된 것인지 구분하고, 확실하지 않으면 그렇다고 쓰세요.

[명세]
{_spec(endpoint)}

[테스트케이스]
{case.title}: {case.steps} (기대 상태 코드 {case.expected_status})

[테스트 코드]
{code}

[실패 내용]
{message}
"""
