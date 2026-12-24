"""결과를 result.json과 report.md로 저장한다."""

import json
from pathlib import Path
from typing import Any

KINDS = {"normal": "정상", "boundary": "경계값", "error": "오류"}


def ratio(part: int, whole: int) -> str:
    return f"{part}/{whole} ({part / whole:.0%})" if whole else "0/0 (해당 없음)"


def write_report(run_dir: Path, summary: dict[str, Any]) -> None:
    (run_dir / "result.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (run_dir / "report.md").write_text(render(summary), encoding="utf-8")


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _block(text: str) -> str:
    fence = "````" if "```" in text else "```"
    return f"{fence}text\n{text}\n{fence}"


def render(summary: dict[str, Any]) -> str:
    counts = summary["counts"]
    lines = ["# API 테스트 리포트", ""]
    if summary["llm"] == "mock":
        lines += [
            "> Mock 모드 결과입니다. TC와 코드는 미리 적어 둔 답이므로, "
            "이 수치는 LLM의 성능이 아닙니다.",
            "",
        ]
    lines += [
        f"- 모델: {summary['llm']}",
        f"- LLM 답변에 걸린 시간: {summary['llm_seconds']:g}초",
        f"- 테스트 대상: 가짜 쇼핑몰 API ({_target(summary['bugs'])})",
        f"- 코드 생성 성공률: {ratio(summary['code_ok'], summary['total'])}",
        f"- 엔드포인트 커버리지: {ratio(summary['covered'], summary['endpoint_count'])}",
        "",
        "| " + " | ".join(counts) + " | 합계 |",
        "|" + "---|" * (len(counts) + 1),
        "| " + " | ".join(str(n) for n in counts.values()) + f" | {summary['total']} |",
        "",
        "## 엔드포인트별 결과",
        "",
        "| 엔드포인트 | " + " | ".join(counts) + " | 코드 재생성 |",
        "|---|" + "---|" * (len(counts) + 1),
    ]
    for e in summary["endpoints"]:
        own = [sum(r["status"] == s for r in e["results"]) for s in counts]
        again = "1회" if e["regenerated"] else ""
        lines.append(f"| {e['label']} | " + " | ".join(map(str, own)) + f" | {again} |")

    for status in counts:
        if status == "PASS":
            continue
        rows = [(e, r) for e in summary["endpoints"] for r in e["results"] if r["status"] == status]
        if not rows:
            continue
        lines += ["", f"## {status} ({len(rows)}건)"]
        for e, r in rows:
            lines += [
                "",
                f"### {r['title']}",
                "",
                f"- 엔드포인트: {e['label']}",
                f"- 테스트: `test_{r['id']}` ({KINDS[r['kind']]})",
                f"- 확인 내용: {r['steps']}",
            ]
            if status == "FAIL":
                explanation = r["explanation"] or (
                    "없음 (Mock 모드)" if summary["llm"] == "mock" else "없음"
                )
                lines.append(f"- 원인 설명(LLM 추정): {explanation}")
            lines += ["", _block(r["message"])]

    problems = [(e["label"], p) for e in summary["endpoints"] for p in e["case_problems"]]
    if problems:
        lines += ["", f"## 버린 TC ({len(problems)}건)", ""]
        lines += [f"- {label}: {_cell(p)}" for label, p in problems]

    lines += ["", "## 전체 TC", "", "| 테스트 | 종류 | 제목 | 결과 |", "|---|---|---|---|"]
    for e in summary["endpoints"]:
        for r in e["results"]:
            lines.append(
                f"| `{r['id']}` | {KINDS[r['kind']]} | {_cell(r['title'])} | {r['status']} |"
            )
    return "\n".join(lines) + "\n"


def _target(bugs: list[str]) -> str:
    return f"버그 {len(bugs)}개: {', '.join(bugs)}" if bugs else "정상 버전"
