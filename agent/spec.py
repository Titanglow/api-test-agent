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


def describe(endpoint: Endpoint, brief: bool = False) -> str:
    """가벼운 모델도 읽을 수 있게 명세를 짧은 글로 바꾼다. 제약과 설명은 빠뜨리지 않는다.

    brief는 대상이 아닌 API용으로, 형식이 모두 같은 422 응답을 뺀다.
    """
    operation = endpoint.detail
    lines = [f"{endpoint.label} - {endpoint.summary}"]
    if text := operation.get("description"):
        lines.append(f"  설명: {text}")
    if operation.get("security"):
        lines.append("  로그인 필요")
    for p in operation.get("parameters", []):
        schema = p["schema"] | {"description": p.get("description", "")}
        lines.append(f"  {p['in']} {_field(p['name'], schema, p.get('required', False))}")
    if body := operation.get("requestBody"):
        lines.append(f"  요청 JSON: {_schema(_json_schema(body))}")
    for status, response in operation["responses"].items():
        if brief and status == "422":
            continue
        schema = _json_schema(response)
        fields = f" {_schema(schema)}" if schema else ""
        lines.append(f"  응답 {status} {_meaning(status, response)}:{fields}")
    return "\n".join(lines)


def checklist(endpoint: Endpoint) -> list[str]:
    """명세에 적힌 규칙을 하나씩 확인할 항목으로 뽑는다. LLM이 빠뜨리지 않게 하기 위해서다.

    명세에 있는 글자만 옮기며, 특정 API에만 맞춘 항목은 넣지 않는다.
    """
    operation = endpoint.detail
    items = ["올바른 요청의 응답 필드"]
    items += [
        f"규칙: {text.strip().rstrip('.')}"
        for text in operation.get("description", "").split(". ")
        if text.strip()
    ]
    for status, response in operation["responses"].items():
        if status.startswith("2"):
            items += [f"응답 값: {x}" for x in _described_fields(_json_schema(response))]
    inputs = [
        _field(p["name"], p["schema"] | {"description": p.get("description", "")}, True)
        for p in operation.get("parameters", [])
    ]
    body = _json_schema(operation.get("requestBody", {}))
    inputs += [_field(k, v, True) for k, v in body.get("properties", {}).items()]
    items += [f"입력값 경계: {x}" for x in inputs if "(" in x]
    items += [
        f"범위 조건: {p['name']} = {p['description']}. 실제 항목의 값과 정확히 같은 값을 넣을 때"
        for p in operation.get("parameters", [])
        if any(word in p.get("description", "") for word in RANGE_WORDS)
    ]
    # "A이거나 B"는 서로 다른 상황이라 나눈다. 묶어 두면 쉬운 쪽 하나만 확인한다.
    items += [
        f"오류 {status}: {situation}"
        for status, response in operation["responses"].items()
        if status.startswith("4") and status != "422"
        for situation in _meaning(status, response).split("이거나 ")
    ]
    return items


def _described_fields(schema: dict[str, Any]) -> list[str]:
    """설명이 붙은 응답 필드. 목록 안의 필드도 찾는다."""
    found = []
    for name, field in schema.get("properties", {}).items():
        if field.get("description"):
            found.append(f"{name} = {field['description']}")
        found += _described_fields(field.get("items", field))
    return found


def _meaning(status: str, response: dict[str, Any]) -> str:
    text = response.get("description", "")
    # FastAPI가 자동으로 붙이는 문구라 작은 모델이 뜻을 놓친다.
    return "입력값이 형식이나 제한을 어김" if text == "Validation Error" else text


def _json_schema(node: dict[str, Any]) -> dict[str, Any]:
    return node.get("content", {}).get("application/json", {}).get("schema", {})


RANGE_WORDS = ("이상", "이하", "초과", "미만")
LIMITS = {
    "minimum": "최소",
    "maximum": "최대",
    "exclusiveMinimum": "초과",
    "exclusiveMaximum": "미만",
    "minLength": "최소 길이",
    "maxLength": "최대 길이",
    "minItems": "최소 개수",
    "maxItems": "최대 개수",
    "pattern": "형식",
    "enum": "가능한 값",
    "default": "기본값",
}


def _field(name: str, schema: dict[str, Any], required: bool) -> str:
    notes = [] if required else ["선택"]
    # "정수 또는 null"은 anyOf로 나뉘어 있어 제약이 안쪽에 들어 있다.
    for part in (schema, *schema.get("anyOf", [])):
        notes += [f"{text} {_plain(part[key])}" for key, text in LIMITS.items() if key in part]
    if schema.get("description"):
        notes.append(schema["description"])
    return f"{name}: {_schema(schema)}" + (f" ({', '.join(notes)})" if notes else "")


def _plain(value: Any) -> Any:
    """1.0을 1로 적는다."""
    return int(value) if isinstance(value, float) and value.is_integer() else value


def _schema(schema: dict[str, Any]) -> str:
    if options := schema.get("anyOf"):
        return " 또는 ".join(dict.fromkeys(_schema(o) for o in options))
    if properties := schema.get("properties"):
        required = schema.get("required", [])
        fields = ", ".join(_field(k, v, k in required) for k, v in properties.items())
        closed = ", 다른 필드는 거절" if schema.get("additionalProperties") is False else ""
        return "{" + fields + closed + "}"
    if schema.get("type") == "array":
        return f"[{_schema(schema.get('items', {}))}]"
    return str(schema.get("type", "any"))
