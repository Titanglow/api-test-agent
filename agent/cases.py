"""LLM이 답한 테스트케이스(TC)를 읽고 검증한다."""

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .spec import Endpoint

MAX_CASES = 12


class CaseDraft(BaseModel):
    """LLM이 채우는 항목."""

    model_config = ConfigDict(extra="ignore")

    title: str = Field(min_length=1)
    kind: Literal["normal", "boundary", "error"]
    steps: str = Field(min_length=1)
    expected_status: int


def answer_schema(endpoint: Endpoint) -> dict[str, Any]:
    """LLM의 TC 답변 형식. 기대 상태 코드는 명세에 있는 값만 고를 수 있다."""
    item = CaseDraft.model_json_schema()
    # 길이 제한이 없으면 모델이 한 항목을 끝없이 이어 쓰는 일이 있다.
    item["properties"]["title"]["maxLength"] = 80
    item["properties"]["steps"]["maxLength"] = 300
    item["properties"]["expected_status"] = {"enum": sorted(endpoint.statuses)}
    cases = {"type": "array", "items": item, "minItems": 1, "maxItems": MAX_CASES}
    return {"type": "object", "properties": {"cases": cases}, "required": ["cases"]}


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    kind: str
    steps: str
    expected_status: int

    @property
    def function(self) -> str:
        return f"test_{self.id}"


def strip_fence(text: str) -> str:
    """답변에 ``` 코드 블록이 있으면 첫 블록의 내용만 꺼낸다."""
    if "```" not in text:
        return text.strip()
    block = text.split("```")[1]
    first, _, rest = block.partition("\n")
    return (rest if first.strip().isalnum() or not first.strip() else block).strip()


def parse_cases(text: str, endpoint: Endpoint) -> tuple[list[Case], list[str]]:
    """(쓸 수 있는 TC, 버린 TC의 이유)를 돌려준다."""
    try:
        rows = json.loads(strip_fence(text))
    except json.JSONDecodeError as e:
        return [], [f"TC 답변이 JSON이 아님: {e}"]
    if isinstance(rows, dict):
        rows = rows.get("cases")
    if not isinstance(rows, list) or not rows:
        return [], ["TC 답변이 비어 있거나 JSON 배열이 아님"]

    cases, problems = [], []
    for number, row in enumerate(rows, start=1):
        try:
            draft = CaseDraft.model_validate(row)
        except ValidationError as e:
            fields = ", ".join(str(x["loc"][0]) if x["loc"] else "형식" for x in e.errors())
            problems.append(f"{number}번 TC의 항목이 잘못됨: {fields}")
            continue
        if draft.expected_status not in endpoint.statuses:
            problems.append(
                f"{number}번 TC의 기대 상태 코드 {draft.expected_status}가 명세에 없음"
            )
            continue
        cases.append(
            Case(
                id=f"{endpoint.id}_{number:02d}",
                title=draft.title,
                kind=draft.kind,
                steps=draft.steps,
                expected_status=draft.expected_status,
            )
        )
    return cases, problems
