"""python -m agent.evaluate [--model 이름]: 심은 버그로 에이전트를 채점한다.

테스트는 한 번만 만든다. 그 테스트를 정상 버전과, 버그를 하나씩만 켠 버전에 똑같이 돌린다.
- 발견: 정상 버전에서 PASS였던 테스트가 그 버그를 켰을 때 FAIL이 됨
- 오신고: 정상 버전에서 FAIL이 남 (서버는 맞으므로 테스트가 틀린 것)
"""

import argparse
import json
import shutil
from pathlib import Path
from typing import Any

from shop_api.bugs import BASIC, BUGS, HOLDOUT

from .cli import add_common_options, open_llm, open_run_dir
from .graph import FAIL, PASS, run_agent
from .llm import LLM
from .report import ratio
from .runner import run_tests, shop_server


def evaluate(llm: LLM, spec: Path, run_dir: Path) -> dict[str, Any]:
    print("  테스트를 만들어 정상 버전에 실행 중", flush=True)
    baseline = run_agent(llm, spec, run_dir)
    passed = {
        f"test_{r['id']}"
        for e in baseline["endpoints"]
        for r in e["results"]
        if r["status"] == PASS
    }
    bugs = {}
    for number, bug_id in enumerate(BUGS, start=1):
        print(f"  버그 {number}/{len(BUGS)} {bug_id} 켜고 실행 중", flush=True)
        bugs[bug_id] = _run_with_bug(bug_id, passed, run_dir)
    counts = baseline["counts"]
    scores = {
        "model": baseline["llm"],
        "llm_seconds": baseline["llm_seconds"],
        "counts": counts,
        "bugs": bugs,
        "found": {
            group: [
                sum(bugs[i]["found"] for i, b in BUGS.items() if b.group == group),
                sum(b.group == group for b in BUGS.values()),
            ]
            for group in (BASIC, HOLDOUT)
        },
        "false_alarms": counts[FAIL],
        "judged": counts[PASS] + counts[FAIL],
        "code_ok": baseline["code_ok"],
        "total": baseline["total"],
        "covered": baseline["covered"],
        "endpoint_count": baseline["endpoint_count"],
    }
    text = json.dumps(scores, ensure_ascii=False, indent=2) + "\n"
    (run_dir / "evaluation.json").write_text(text, encoding="utf-8")
    (run_dir / "evaluation.md").write_text(render(scores), encoding="utf-8")
    return scores


def _run_with_bug(bug_id: str, passed: set[str], run_dir: Path) -> dict[str, Any]:
    if not passed:
        return {"found": False, "tests": [], "note": "정상 버전에서 통과한 테스트가 없음"}
    folder = run_dir / "bugs" / bug_id / "tests"
    shutil.copytree(run_dir / "tests", folder)
    with shop_server([bug_id], folder.parent / "server.log") as port:
        rows, stopped = run_tests(folder, port)
    tests = sorted(
        r["function"]
        for r in rows
        if r["outcome"] == "fail" and r.get("function") in passed
    )
    return {"found": bool(tests), "tests": tests, "note": stopped}


def score_lines(scores: dict[str, Any]) -> list[tuple[str, str]]:
    return [
        *(
            (f"심은 버그 발견율 ({group})", ratio(*found))
            for group, found in scores["found"].items()
        ),
        ("정상 기능 오신고율", ratio(scores["false_alarms"], scores["judged"])),
        ("코드 생성 성공률", ratio(scores["code_ok"], scores["total"])),
        ("엔드포인트 커버리지", ratio(scores["covered"], scores["endpoint_count"])),
    ]


def render(scores: dict[str, Any]) -> str:
    lines = [f"# 채점 결과: {scores['model']}", ""]
    if scores["model"] == "mock":
        lines += ["> 미리 적어 둔 답을 채점한 것이므로 LLM의 성능이 아닙니다.", ""]
    lines += ["| 지표 | 값 |", "|---|---|"]
    lines += [f"| {name} | {value} |" for name, value in score_lines(scores)]
    counts = ", ".join(f"{k} {v}" for k, v in scores["counts"].items())
    lines += [
        "",
        f"- 정상 버전 결과: {counts}",
        f"- LLM 답변에 걸린 시간: {scores['llm_seconds']:g}초",
        "- 오신고율의 분모는 정상 버전에서 PASS나 FAIL이 나온 테스트 수",
        "- 기본: 지시문을 고칠 때 쓴 버그. 검증: 지시문을 고친 뒤 심은 버그",
        "",
        "| 심은 버그 | 묶음 | 종류 | 발견 | 찾아낸 테스트 |",
        "|---|---|---|---|---|",
    ]
    for bug_id, result in scores["bugs"].items():
        tests = ", ".join(f"`{t}`" for t in result["tests"]) or result["note"]
        found = "O" if result["found"] else "X"
        bug = BUGS[bug_id]
        lines.append(f"| `{bug_id}` | {bug.group} | {bug.kind} | {found} | {tests} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m agent.evaluate")
    add_common_options(parser)
    args = parser.parse_args()
    run_dir = open_run_dir(parser, args.out)
    scores = evaluate(open_llm(args.model, args.ollama_url), args.spec, run_dir)
    for name, value in score_lines(scores):
        print(f"{name}: {value}")
    print(f"채점 결과: {run_dir / 'evaluation.md'}")


if __name__ == "__main__":
    main()
