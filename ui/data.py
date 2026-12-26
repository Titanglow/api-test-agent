"""runs/와 results/에 저장된 결과를 읽는다. 화면 코드와 나눠 두어 따로 테스트한다."""

import ast
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx

from agent.report import ratio
from shop_api.bugs import BASIC, BUGS, HOLDOUT


@dataclass(frozen=True)
class Run:
    path: Path
    summary: dict[str, Any]  # result.json
    scores: dict[str, Any] | None  # evaluation.json. 채점하지 않은 실행이면 None
    finished: datetime

    @property
    def label(self) -> str:
        kind = "채점" if self.scores else "실행"
        when = self.finished.strftime("%m-%d %H:%M")
        return f"{when} · {self.summary['llm']} · {kind} · {self.path.name}"


def _read(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def list_runs(root: Path) -> list[Run]:
    """끝까지 돈 실행만 최근 것부터. 중간에 멈춘 폴더는 result.json이 없어 빠진다."""
    runs = []
    for path in root.glob("*/result.json"):
        if summary := _read(path):
            scores = _read(path.parent / "evaluation.json")
            finished = datetime.fromtimestamp(path.stat().st_mtime)
            runs.append(Run(path.parent, summary, scores, finished))
    return sorted(runs, key=lambda r: r.finished, reverse=True)


def list_records(folder: Path) -> list[dict[str, Any]]:
    """저장소에 올려 둔 측정 기록. 파일 이름이 날짜로 시작하며 최근 것부터 돌려준다."""
    return [data for path in sorted(folder.glob("*.json"), reverse=True) if (data := _read(path))]


def found_by_group(scores: dict[str, Any]) -> dict[str, tuple[int, int]]:
    """묶음별 (찾은 수, 전체 수). 검증 버그가 없던 때의 결과는 기본만 있다."""
    found = scores["found"]
    if isinstance(found, int):
        return {BASIC: (found, scores["bug_count"])}
    return {group: (n, total) for group, (n, total) in found.items()}


def score_row(scores: dict[str, Any], source: str) -> dict[str, str]:
    found = found_by_group(scores)
    minutes = scores["llm_seconds"] / 60
    return {
        "모델": scores["model"],
        "발견율 (기본)": ratio(*found[BASIC]),
        "발견율 (검증)": ratio(*found[HOLDOUT]) if HOLDOUT in found else "재지 않음",
        "오신고율": ratio(scores["false_alarms"], scores["judged"]),
        "코드 생성 성공률": ratio(scores["code_ok"], scores["total"]),
        "커버리지": ratio(scores["covered"], scores["endpoint_count"]),
        "실행 오류": str(scores["counts"]["실행 오류"]),
        "LLM 시간": f"{minutes:.0f}분" if minutes >= 1 else f"{scores['llm_seconds']:.0f}초",
        "출처": source,
    }


def bug_rows(columns: dict[str, dict[str, Any]]) -> list[dict[str, str]]:
    """버그마다 한 줄, 측정마다 한 열. 그 측정에 없던 버그는 빈칸으로 둔다."""
    rows = []
    for bug in BUGS.values():
        row = {"심은 버그": bug.id, "묶음": bug.group, "종류": bug.kind}
        for name, scores in columns.items():
            result = scores["bugs"].get(bug.id)
            row[name] = "" if result is None else "O" if result["found"] else "X"
        rows.append(row)
    return rows


def test_code(run: Run, endpoint_id: str, function: str) -> str:
    """실제로 실행한 테스트 함수의 코드. 생성 실패면 마지막으로 만든 코드에서 찾는다."""
    candidates = [
        run.path / "tests" / f"test_{endpoint_id}.py",
        run.path / "generated" / f"{endpoint_id}_2.py",
        run.path / "generated" / f"{endpoint_id}_1.py",
    ]
    for path in candidates:
        try:
            source = path.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, SyntaxError, ValueError):
            continue
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == function:
                return ast.get_source_segment(source, node) or ""
    return ""


def ollama_models(url: str) -> list[str] | None:
    """받아 둔 Ollama 모델 이름. 연결할 수 없으면 None."""
    try:
        r = httpx.get(f"{url}/api/tags", timeout=2, trust_env=False).raise_for_status()
        return sorted(m["name"] for m in r.json()["models"])
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, KeyError, TypeError):
        return None
