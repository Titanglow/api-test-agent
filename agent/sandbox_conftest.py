"""생성된 테스트와 함께 실행 폴더에 conftest.py로 복사되는 파일.

- 테스트 대상 서버(127.0.0.1의 지정한 포트) 말고는 접속하지 못하게 막는다.
- 테스트마다 서버를 초기화한 client를 넘긴다.
- 결과를 한 건씩 바로 파일에 적어, 중간에 멈춰도 끝난 결과는 남긴다.
"""

import json
import os
import sys
import uuid

import httpx
import pytest

HOST = "127.0.0.1"
PORT = int(os.environ["TARGET_PORT"])
RESULTS = os.environ["TARGET_RESULTS"]


class Blocked(PermissionError):
    pass


def _guard(event, args):
    if event == "socket.connect":
        address = args[1]
        allowed = isinstance(address, tuple) and address[:2] == (HOST, PORT)
    elif event == "socket.getaddrinfo":
        allowed = args[0] in (HOST, HOST.encode())
    else:
        allowed = event not in (
            "os.exec", "os.posix_spawn", "os.spawn", "os.startfile", "os.system",
            "socket.bind", "socket.sendto", "subprocess.Popen",
        )  # fmt: skip
    if not allowed:
        raise Blocked(f"허용하지 않은 동작을 막았습니다: {event}")


_last_error = ""  # 바로 앞 요청이 거절됐으면 그 내용


def _remember(response):
    global _last_error
    _last_error = ""
    if response.is_error:
        response.read()
        r = response.request
        _last_error = f"{r.method} {r.url.path} {response.status_code} {response.text[:300]}"


# 한 번 걸면 테스트 코드에서 풀 수 없다.
sys.addaudithook(_guard)


@pytest.fixture
def client():
    with httpx.Client(
        base_url=f"http://{HOST}:{PORT}",
        timeout=10,
        trust_env=False,
        event_hooks={"response": [_remember]},
    ) as c:
        c.post("/__reset").raise_for_status()  # 앞 테스트의 _last_error도 함께 지워진다
        yield c


@pytest.fixture
def new_user(client):
    """new_user()를 부를 때마다 새로 가입하고 로그인해 인증 헤더를 돌려준다."""

    def create():
        body = {"email": f"{uuid.uuid4().hex}@example.com", "password": "password123"}
        client.post("/auth/signup", json={**body, "name": "tester"}).raise_for_status()
        r = client.post("/auth/login", json=body).raise_for_status()
        return {"Authorization": f"Bearer {r.json()['access_token']}"}

    return create


def _write(**row):
    with open(RESULTS, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    report = yield
    if call.when != "call" and report.passed:
        return report
    if report.passed:
        outcome, message = "pass", ""
    elif call.when == "call" and call.excinfo.errisinstance(AssertionError):
        outcome, message = "fail", str(call.excinfo.value)
    else:
        outcome, message = "error", call.excinfo.exconly()
        if _last_error:
            message += f"\n바로 앞 요청이 거절됨: {_last_error}"
    _write(function=item.name, outcome=outcome, message=message)
    return report


def pytest_collectreport(report):
    if report.failed:
        _write(file=os.path.basename(report.nodeid), outcome="error", message=report.longreprtext)
