"""LLM 연결부. 지금은 미리 적어 둔 답을 돌려주는 Mock만 있다."""

from pathlib import Path
from typing import Literal, Protocol

Kind = Literal["cases", "code", "explain"]


class LLMError(RuntimeError):
    """답을 받지 못했다. 생성 실패로 기록한다."""


class LLM(Protocol):
    name: str

    def ask(self, kind: Kind, endpoint_id: str, attempt: int, prompt: str) -> str:
        """prompt에 대한 답. 앞의 세 값은 기록과 Mock의 답 찾기에만 쓴다."""
        ...


class MockLLM:
    """mock_answers/에 미리 적어 둔 답을 돌려준다.

    LLM 없이 전체 흐름을 확인하는 용도이며, 여기서 나온 수치는 LLM의 성능이 아니다.
    """

    name = "mock"

    def __init__(self, folder: Path = Path(__file__).with_name("mock_answers")) -> None:
        self.folder = folder

    def ask(self, kind: Kind, endpoint_id: str, attempt: int, prompt: str) -> str:
        if kind == "explain":
            return ""  # 실패를 보지 않고 적어 둔 설명은 가짜 결과가 된다
        name = "cases.json" if kind == "cases" else f"code_{attempt}.py"
        path = self.folder / endpoint_id / name
        if not path.is_file():
            raise LLMError(f"Mock 답이 없음: {endpoint_id}/{name}")
        return path.read_text(encoding="utf-8")
