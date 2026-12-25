"""전체 흐름을 정해진 답을 주는 가짜 LLM으로 확인한다."""

import json

import pytest

from agent import graph
from agent.graph import FAIL, GEN_FAILED, PASS, RUN_ERROR, run_agent
from agent.llm import LLMError, MockLLM
from shop_api.bugs import BUGS
from shop_api.export_openapi import OUTPUT

CASES = json.dumps(
    [
        {"title": f"조회 {n}", "kind": "normal", "steps": "조회", "expected_status": 200}
        for n in (1, 2)
    ]
)


def function(number, check="assert r.json()['id'] == 1"):
    return f"""
def test_get_product_0{number}(client):
    r = client.get("/products/1")
    assert r.status_code == 200
    {check}
"""


class ScriptedLLM:
    """get_product에만 정해진 답을 주고 나머지 엔드포인트는 실패한다."""

    name = "scripted"

    def __init__(self, *codes, cases=CASES):
        self.codes, self.cases, self.asked = codes, cases, []

    def ask(self, kind, endpoint_id, attempt, prompt, schema=None):
        self.asked.append((kind, endpoint_id, attempt, prompt))
        if endpoint_id != "get_product":
            raise LLMError("답 없음")
        if kind == "cases":
            return self.cases
        if kind == "explain":
            return "추정 원인"
        if attempt > len(self.codes):
            raise LLMError("답 없음")
        return self.codes[attempt - 1]

    def prompts(self, kind):
        return [p for k, i, _, p in self.asked if k == kind and i == "get_product"]


def run(llm, tmp_path, bugs=()):
    summary = run_agent(llm, OUTPUT, tmp_path / "run", bugs)
    target = next(e for e in summary["endpoints"] if e["id"] == "get_product")
    return summary, target, [r["status"] for r in target["results"]]


def test_missing_answers_are_not_hidden(tmp_path):
    summary, _, statuses = run(ScriptedLLM(function(1) + function(2)), tmp_path)
    assert statuses == [PASS, PASS]
    assert (summary["covered"], summary["endpoint_count"]) == (1, 9)
    assert sum(e["case_problems"] == ["답 없음"] for e in summary["endpoints"]) == 8
    assert "버린 TC (8건)" in (tmp_path / "run" / "report.md").read_text(encoding="utf-8")


def test_rejected_code_is_regenerated_with_the_reason(tmp_path):
    weak = function(1) + function(2, "")
    llm = ScriptedLLM(weak, function(1) + function(2))
    _, target, statuses = run(llm, tmp_path)
    assert statuses == [PASS, PASS]
    assert target["regenerated"]
    first, second = llm.prompts("code")
    assert "고칠 점" not in first
    assert "test_get_product_02: 응답 필드를 확인하는 assert가 없음" in second


def test_regenerates_only_once_and_runs_what_passed(tmp_path):
    weak = function(1) + function(2, "")
    llm = ScriptedLLM(weak, weak, function(1) + function(2))
    summary, _, statuses = run(llm, tmp_path)
    assert len(llm.prompts("code")) == 2
    assert statuses == [PASS, GEN_FAILED]
    assert (summary["code_ok"], summary["total"]) == (1, 2)


def test_cases_are_asked_again_only_when_none_is_usable(tmp_path):
    class Flaky(ScriptedLLM):
        def ask(self, kind, endpoint_id, attempt, prompt, schema=None):
            answer = super().ask(kind, endpoint_id, attempt, prompt, schema)
            if kind == "cases" and attempt == 1:
                raise LLMError("시간 초과")
            return answer

    llm = Flaky(function(1) + function(2))
    _, target, statuses = run(llm, tmp_path)
    assert statuses == [PASS, PASS]
    assert target["case_problems"] == []
    assert len(llm.prompts("cases")) == 2


def test_unsafe_code_never_runs(tmp_path):
    unsafe = "import os\n" + function(1) + function(2) + "    os.getcwd()\n"
    summary, _, statuses = run(ScriptedLLM(unsafe, unsafe), tmp_path)
    assert statuses == [GEN_FAILED, GEN_FAILED]
    assert list((tmp_path / "run" / "tests").iterdir()) == []
    assert summary["covered"] == 0


def test_fail_and_run_error_are_separated(tmp_path):
    code = function(1, "assert r.json()['id'] == 2") + function(2, "assert r.json()['x'] == 1")
    llm = ScriptedLLM(code)
    _, target, statuses = run(llm, tmp_path)
    assert statuses == [FAIL, RUN_ERROR]
    assert target["results"][0]["explanation"] == "추정 원인"
    assert "KeyError" in target["results"][1]["message"]
    assert len(llm.prompts("explain")) == 1  # 실행 오류에는 원인 설명을 붙이지 않는다


@pytest.mark.parametrize(
    "run_tests",
    [lambda folder, port: ([], "중단됨"), lambda folder, port: ([], "")],
)
def test_missing_results_are_run_errors(tmp_path, monkeypatch, run_tests):
    monkeypatch.setattr(graph, "run_tests", run_tests)
    _, _, statuses = run(ScriptedLLM(function(1) + function(2)), tmp_path)
    assert statuses == [RUN_ERROR, RUN_ERROR]


def test_server_failure_is_run_error(tmp_path):
    llm = ScriptedLLM(function(1) + function(2))
    _, target, statuses = run(llm, tmp_path, bugs=["no-such-bug"])
    assert statuses == [RUN_ERROR, RUN_ERROR]
    assert "켜지지 않았습니다" in target["results"][0]["message"]


def test_mock_passes_on_normal_version(tmp_path):
    summary = run_agent(MockLLM(), OUTPUT, tmp_path / "run")
    assert summary["counts"] == {PASS: 32, FAIL: 0, RUN_ERROR: 0, GEN_FAILED: 0}
    assert summary["covered"] == 9
    assert [e["id"] for e in summary["endpoints"] if e["regenerated"]] == ["get_cart"]


def test_mock_fails_on_buggy_version_without_leaking_bug_names(tmp_path):
    class Spy(MockLLM):
        prompts = []

        def ask(self, kind, endpoint_id, attempt, prompt, schema=None):
            self.prompts.append(prompt)
            return super().ask(kind, endpoint_id, attempt, prompt, schema)

    summary = run_agent(Spy(), OUTPUT, tmp_path / "run", list(BUGS))
    failed = {
        r["id"] for e in summary["endpoints"] for r in e["results"] if r["status"] == FAIL
    }
    assert failed == {
        "signup_04", "list_products_02", "get_cart_02", "create_order_02", "get_order_03",
        "list_products_04", "create_order_03", "login_02",
        "remove_cart_item_02", "signup_02", "add_cart_item_02", "get_cart_03",
    }  # fmt: skip
    assert not [p for p in Spy.prompts if any(name in p for name in BUGS)]
    report = (tmp_path / "run" / "report.md").read_text(encoding="utf-8")
    assert "LLM의 성능이 아닙니다" in report
