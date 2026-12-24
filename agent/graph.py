"""명세 읽기 → TC 생성 → 코드 생성 → 코드 검사 → 실행 → 결과 정리."""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from . import prompts
from .cases import Case, answer_schema, parse_cases, strip_fence
from .checker import CheckResult, check_code, clean_code, keep_functions
from .llm import LLM, LLMError, RecordingLLM
from .report import write_report
from .runner import ServerError, run_tests, shop_server
from .spec import Endpoint, load_endpoints

MAX_ATTEMPTS = 2  # 처음 1회 + 재생성 1회

PASS = "PASS"
FAIL = "FAIL"
RUN_ERROR = "실행 오류"
GEN_FAILED = "생성 실패"


@dataclass
class Result:
    """TC 하나의 최종 결과."""

    case: Case
    endpoint_id: str
    status: str
    message: str = ""
    explanation: str = ""


class State(TypedDict, total=False):
    endpoints: list[Endpoint]
    cases: dict[str, list[Case]]  # 엔드포인트 id -> TC
    case_problems: dict[str, list[str]]  # TC를 만들지 못했거나 버린 이유
    attempt: int
    code: dict[str, str]
    checks: dict[str, CheckResult]
    first_try_ok: list[str]  # 재생성 없이 검사를 통과한 엔드포인트
    results: list[Result]
    summary: dict[str, Any]


def run_agent(
    llm: LLM, spec: Path, run_dir: Path, bugs: Sequence[str] = ()
) -> dict[str, Any]:
    """전체 흐름을 한 번 실행하고 요약을 돌려준다. 산출물은 run_dir에 남는다."""
    run_dir.mkdir(parents=True)
    recorder = RecordingLLM(llm, run_dir / "llm.jsonl")
    final = build_graph(recorder, spec, run_dir, bugs).compile().invoke({})
    summary = final["summary"] | {"llm_seconds": round(recorder.seconds, 1)}
    write_report(run_dir, summary)
    return summary


def build_graph(llm: LLM, spec: Path, run_dir: Path, bugs: Sequence[str]) -> StateGraph:
    def load_spec(state: State) -> State:
        return {"endpoints": load_endpoints(spec), "attempt": 0}

    def generate_cases(state: State) -> State:
        cases, problems = {}, {}
        for e in state["endpoints"]:
            prompt = prompts.cases_prompt(e, state["endpoints"])
            for attempt in range(1, MAX_ATTEMPTS + 1):
                try:
                    answer = llm.ask("cases", e.id, attempt, prompt, answer_schema(e))
                    cases[e.id], problems[e.id] = parse_cases(answer, e)
                except LLMError as error:
                    cases[e.id], problems[e.id] = [], [str(error)]
                if cases[e.id]:  # 쓸 수 있는 TC가 하나도 없을 때만 다시 묻는다
                    break
        return {"cases": cases, "case_problems": problems}

    def generate_code(state: State) -> State:
        attempt = state["attempt"] + 1
        code = dict(state.get("code", {}))
        checks = dict(state.get("checks", {}))
        for e in state["endpoints"]:
            cases = state["cases"][e.id]
            previous = checks.get(e.id)
            if not cases or (previous and previous.ok):
                continue
            prompt = prompts.code_prompt(
                e,
                state["endpoints"],
                cases,
                previous=code.get(e.id, ""),
                problems=previous.messages() if previous else None,
            )
            try:
                answer = strip_fence(llm.ask("code", e.id, attempt, prompt)) + "\n"
            except LLMError as error:
                # 이전 답이 있으면 그 답과 검사 결과를 그대로 둔다.
                if previous is None or not code.get(e.id):
                    code[e.id] = ""
                    checks[e.id] = CheckResult(file_problems=[str(error)])
                continue
            checks.pop(e.id, None)
            _save(run_dir / "generated" / f"{e.id}_{attempt}.py", answer)
            code[e.id] = clean_code(answer)
        return {"attempt": attempt, "code": code, "checks": checks}

    def check(state: State) -> State:
        checks = dict(state["checks"])
        for e in state["endpoints"]:
            if e.id in state["code"] and e.id not in checks:
                checks[e.id] = check_code(
                    state["code"][e.id], state["cases"][e.id], e, state["endpoints"]
                )
        update: State = {"checks": checks}
        if state["attempt"] == 1:
            update["first_try_ok"] = [i for i, c in checks.items() if c.ok]
        return update

    def after_check(state: State) -> str:
        failed = any(not c.ok for c in state["checks"].values())
        return "retry" if failed and state["attempt"] < MAX_ATTEMPTS else "run"

    def run(state: State) -> State:
        results: list[Result] = []
        ready: list[tuple[Endpoint, Case]] = []
        folder = run_dir / "tests"
        folder.mkdir()
        for e in state["endpoints"]:
            check_result = state["checks"].get(e.id)
            usable = []
            for case in state["cases"][e.id]:
                reasons = check_result.file_problems or check_result.case_problems.get(
                    case.id
                )
                if reasons:
                    message = "\n".join(reasons)
                    results.append(Result(case, e.id, GEN_FAILED, message))
                else:
                    usable.append(case)
            if usable:
                ready += [(e, c) for c in usable]
                _save(folder / f"test_{e.id}.py", keep_functions(state["code"][e.id], usable))
        if ready:
            results += _execute(ready, folder, run_dir, bugs)
        return {"results": results}

    def summarize(state: State) -> State:
        by_id = {e.id: e for e in state["endpoints"]}
        for r in state["results"]:
            if r.status != FAIL:
                continue
            prompt = prompts.explain_prompt(
                by_id[r.endpoint_id], r.case, state["code"][r.endpoint_id], r.message
            )
            try:
                r.explanation = llm.ask("explain", r.endpoint_id, 1, prompt).strip()
            except LLMError as error:
                r.explanation = f"(설명 생성 실패: {error})"
        return {"summary": _summary(state, llm.name, bugs)}

    graph = StateGraph(State)
    graph.add_node("load_spec", load_spec)
    graph.add_node("generate_cases", generate_cases)
    graph.add_node("generate_code", generate_code)
    graph.add_node("check_code", check)
    graph.add_node("run_tests", run)
    graph.add_node("summarize", summarize)
    graph.add_edge(START, "load_spec")
    graph.add_edge("load_spec", "generate_cases")
    graph.add_edge("generate_cases", "generate_code")
    graph.add_edge("generate_code", "check_code")
    graph.add_conditional_edges(
        "check_code", after_check, {"retry": "generate_code", "run": "run_tests"}
    )
    graph.add_edge("run_tests", "summarize")
    graph.add_edge("summarize", END)
    return graph


def _save(path: Path, text: str) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _execute(
    ready: list[tuple[Endpoint, Case]], folder: Path, run_dir: Path, bugs: Sequence[str]
) -> list[Result]:
    """실행 결과를 TC에 연결한다. 결과가 없는 TC는 통과가 아니라 실행 오류다."""
    try:
        with shop_server(bugs, run_dir / "server.log") as port:
            rows, stopped = run_tests(folder, port)
    except ServerError as error:
        rows, stopped = [], str(error)
    by_function = {r["function"]: r for r in rows if "function" in r}
    by_file = {r["file"]: r for r in rows if "file" in r}
    statuses = {"pass": PASS, "fail": FAIL, "error": RUN_ERROR}
    results = []
    for e, case in ready:
        row = by_function.get(case.function) or by_file.get(f"test_{e.id}.py")
        if row:
            status, message = statuses[row["outcome"]], row["message"]
        else:
            status, message = RUN_ERROR, stopped or "실행 결과가 기록되지 않음"
        results.append(Result(case, e.id, status, message))
    return results


def _summary(state: State, llm_name: str, bugs: Sequence[str]) -> dict[str, Any]:
    results = state["results"]
    endpoints = []
    for e in state["endpoints"]:
        own = [r for r in results if r.endpoint_id == e.id]
        endpoints.append(
            {
                "id": e.id,
                "label": e.label,
                "regenerated": e.id in state["checks"] and e.id not in state["first_try_ok"],
                "case_problems": state["case_problems"][e.id],
                "results": [
                    asdict(r.case)
                    | {
                        "status": r.status,
                        "message": r.message,
                        "explanation": r.explanation,
                    }
                    for r in sorted(own, key=lambda r: r.case.id)
                ],
            }
        )
    counts = {
        s: sum(r.status == s for r in results) for s in (PASS, FAIL, RUN_ERROR, GEN_FAILED)
    }
    # 테스트가 끝까지 돌아 PASS나 FAIL이 나온 엔드포인트만 확인한 것으로 센다.
    covered = {r.endpoint_id for r in results if r.status in (PASS, FAIL)}
    return {
        "llm": llm_name,
        "bugs": list(bugs),
        "counts": counts,
        "total": len(results),
        "code_ok": len(results) - counts[GEN_FAILED],
        "covered": len(covered),
        "endpoint_count": len(endpoints),
        "endpoints": endpoints,
    }
