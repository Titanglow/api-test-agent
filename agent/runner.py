"""가짜 서버를 켜고, 검사를 통과한 테스트 코드를 별도 프로세스의 pytest로 실행한다."""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

import httpx

HOST = "127.0.0.1"
REPO = Path(__file__).resolve().parent.parent
MESSAGE_LIMIT = 1500


class ServerError(RuntimeError):
    """테스트 대상 서버를 켜지 못했다."""


def _env(**extra: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    return env | {"PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"} | extra


def _free_port() -> int:
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


@contextmanager
def shop_server(bugs: Sequence[str], log: Path, timeout: float = 30) -> Iterator[int]:
    """가짜 쇼핑몰 서버를 켜고 포트를 넘긴다. 끝나면 반드시 끈다."""
    port = _free_port()
    command = [sys.executable, "-m", "shop_api", "--port", str(port)]
    if bugs:
        command += ["--bugs", *bugs]
    with log.open("w", encoding="utf-8") as out:
        process = subprocess.Popen(
            command, cwd=REPO, env=_env(), stdout=out, stderr=subprocess.STDOUT
        )
        try:
            _wait_until_ready(process, port, log, timeout)
            yield port
        finally:
            process.terminate()
            process.wait(timeout=10)


def _wait_until_ready(
    process: subprocess.Popen, port: int, log: Path, timeout: float
) -> None:
    deadline = time.monotonic() + timeout
    with httpx.Client(trust_env=False, timeout=1) as client:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                client.get(f"http://{HOST}:{port}/openapi.json").raise_for_status()
                return
            except httpx.HTTPError:
                time.sleep(0.1)
    raise ServerError(f"가짜 서버가 켜지지 않았습니다. 로그: {log}")


def run_tests(folder: Path, port: int, timeout: float = 300) -> tuple[list[dict], str]:
    """folder의 test_*.py를 실행한다. (한 건씩의 결과, 중단된 이유)를 돌려준다."""
    shutil.copy(Path(__file__).with_name("sandbox_conftest.py"), folder / "conftest.py")
    (folder / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    results = folder.parent / "results.jsonl"
    results.write_text("", encoding="utf-8")
    command = [
        sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
        "--continue-on-collection-errors", "--import-mode=importlib",
    ]  # fmt: skip
    env = _env(
        TARGET_PORT=str(port),
        TARGET_RESULTS=str(results.resolve()),
        PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
    )
    stopped = ""
    with (folder.parent / "pytest.log").open("w", encoding="utf-8") as out:
        try:
            code = subprocess.run(
                command, cwd=folder, env=env, stdout=out,
                stderr=subprocess.STDOUT, timeout=timeout,
            ).returncode  # fmt: skip
            if code not in (0, 1):  # 0: 모두 통과, 1: 실패한 테스트 있음
                stopped = f"pytest가 비정상 종료됨 (코드 {code})"
        except subprocess.TimeoutExpired:
            stopped = f"제한 시간 {timeout:g}초를 넘겨 중단됨"
    rows = [
        json.loads(line) for line in results.read_text(encoding="utf-8").splitlines()
    ]
    for row in rows:
        row["message"] = row["message"][:MESSAGE_LIMIT]
    return rows, stopped
