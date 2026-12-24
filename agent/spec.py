"""openapi.json을 읽어 엔드포인트 목록으로 바꾼다."""

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

METHODS = ("get", "post", "put", "patch", "delete")


@dataclass(frozen=True)
class Endpoint:
    id: str  # operationId. 함수와 파일 이름에 쓰므로 영문·숫자·_만 남긴다
    method: str  # 소문자
    path: str
    summary: str
    statuses: frozenset[int]  # 명세에 적힌 응답 코드
    detail: dict[str, Any]  # $ref를 모두 펼친 operation

    @property
    def label(self) -> str:
        return f"{self.method.upper()} {self.path}"


def _resolve(node: Any, root: dict[str, Any], seen: tuple[str, ...] = ()) -> Any:
    """#/components/... 참조를 실제 내용으로 바꾼다. 순환 참조는 그대로 둔다."""
    if isinstance(node, list):
        return [_resolve(x, root, seen) for x in node]
    if not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/") and ref not in seen:
        target: Any = root
        for part in ref[2:].split("/"):
            target = target[part.replace("~1", "/").replace("~0", "~")]
        return _resolve(target, root, (*seen, ref))
    return {k: _resolve(v, root, seen) for k, v in node.items()}


def load_endpoints(path: Path) -> list[Endpoint]:
    root = json.loads(path.read_text(encoding="utf-8"))
    endpoints = [
        Endpoint(
            id=re.sub(r"\W", "_", operation["operationId"]),
            method=method,
            path=url,
            summary=operation.get("summary", ""),
            statuses=frozenset(int(s) for s in operation["responses"] if s.isdigit()),
            detail=_resolve(operation, root),
        )
        for url, item in root["paths"].items()
        for method, operation in item.items()
        if method in METHODS
    ]
    if not endpoints:
        raise ValueError(f"엔드포인트가 없는 명세입니다: {path}")
    return endpoints
