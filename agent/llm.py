"""LLM 연결부. 모델 이름이 mock이면 미리 적어 둔 답을, 아니면 Ollama를 쓴다."""

import json
import time
from pathlib import Path
from typing import Any, Literal, Protocol

import httpx

Kind = Literal["cases", "code", "explain"]
RETRY_TEMPERATURE = 0.5
MAX_ANSWER_TOKENS = 3000  # 끝없이 이어 쓰는 답을 시간 초과 전에 끊는다


class LLMError(RuntimeError):
    """답을 받지 못했다. 생성 실패로 기록한다."""


class LLM(Protocol):
    name: str

    def ask(
        self,
        kind: Kind,
        endpoint_id: str,
        attempt: int,
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> str:
        """prompt에 대한 답. schema가 있으면 그 형식의 JSON으로 답한다.

        kind, endpoint_id, attempt는 기록과 Mock의 답 찾기에만 쓴다.
        """
        ...


class MockLLM:
    """mock_answers/에 미리 적어 둔 답을 돌려준다.

    LLM 없이 전체 흐름을 확인하는 용도이며, 여기서 나온 수치는 LLM의 성능이 아니다.
    """

    name = "mock"

    def __init__(self, folder: Path = Path(__file__).with_name("mock_answers")) -> None:
        self.folder = folder

    def ask(
        self,
        kind: Kind,
        endpoint_id: str,
        attempt: int,
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> str:
        if kind == "explain":
            return ""  # 실패를 보지 않고 적어 둔 설명은 가짜 결과가 된다
        name = "cases.json" if kind == "cases" else f"code_{attempt}.py"
        path = self.folder / endpoint_id / name
        if not path.is_file():
            raise LLMError(f"Mock 답이 없음: {endpoint_id}/{name}")
        return path.read_text(encoding="utf-8")


class OllamaLLM:
    """Ollama 서버에 묻는다.

    같은 모델이면 되도록 같은 답이 나오게 온도를 0으로 둔다. 다시 만들 때만 온도를 올린다.
    0으로 두면 틀린 답을 글자까지 똑같이 되풀이하기 때문이다. seed는 고정한다.
    """

    def __init__(
        self,
        model: str,
        url: str,
        num_ctx: int = 12288,
        timeout: float = 600,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.name = model
        self.num_ctx = num_ctx
        self.client = httpx.Client(
            base_url=url, timeout=timeout, trust_env=False, transport=transport
        )

    def check(self) -> None:
        """서버가 켜져 있고 모델을 받아 두었는지 시작 전에 확인한다."""
        try:
            r = self.client.post("/api/show", json={"model": self.name}, timeout=10)
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama에 연결할 수 없습니다 ({self.client.base_url}): {e}") from e
        if r.status_code == 404:
            raise LLMError(
                f"Ollama에 모델이 없습니다: {self.name} (ollama pull {self.name})"
            )
        if r.is_error:
            raise LLMError(f"Ollama 오류 {r.status_code}: {r.text[:300]}")

    def ask(
        self,
        kind: Kind,
        endpoint_id: str,
        attempt: int,
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "think": False,
            "options": {
                "temperature": 0 if attempt == 1 else RETRY_TEMPERATURE,
                "seed": attempt,
                "num_ctx": self.num_ctx,
                "num_predict": MAX_ANSWER_TOKENS,
            },
        }
        if schema:
            body["format"] = schema
        try:
            r = self.client.post("/api/chat", json=body)
            r.raise_for_status()
            data = r.json()
            answer = data["message"]["content"]
        except httpx.TimeoutException as e:
            raise LLMError("Ollama 답변 시간 초과") from e
        except httpx.HTTPStatusError as e:
            detail = e.response.text[:300]
            raise LLMError(f"Ollama 오류 {e.response.status_code}: {detail}") from e
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise LLMError(f"Ollama 답변을 읽을 수 없음: {e!r}") from e
        used = data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
        if data.get("done_reason") == "length" or used >= self.num_ctx:
            raise LLMError(f"답변이 길이 제한에 걸려 잘림")
        if not answer.strip():
            raise LLMError("빈 답변")
        return answer


class RecordingLLM:
    """모든 질문과 답, 걸린 시간을 파일에 남기고 진행 상황을 알린다."""

    def __init__(self, inner: LLM, path: Path) -> None:
        self.inner, self.path = inner, path
        self.name = inner.name
        self.seconds = 0.0

    def ask(
        self,
        kind: Kind,
        endpoint_id: str,
        attempt: int,
        prompt: str,
        schema: dict[str, Any] | None = None,
    ) -> str:
        row = {"kind": kind, "endpoint": endpoint_id, "attempt": attempt, "prompt": prompt}
        started = time.monotonic()
        try:
            row["answer"] = self.inner.ask(kind, endpoint_id, attempt, prompt, schema)
            return row["answer"]
        except LLMError as e:
            row["error"] = str(e)
            raise
        finally:
            row["seconds"] = round(time.monotonic() - started, 2)
            self.seconds += row["seconds"]
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if self.name != "mock":
                note = f" 실패: {row['error']}" if "error" in row else ""
                print(f"  {kind} {endpoint_id} {row['seconds']:.0f}초{note}", flush=True)
