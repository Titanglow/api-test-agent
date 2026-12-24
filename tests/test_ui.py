import json
import time

import pytest
from streamlit.testing.v1 import AppTest

from agent.evaluate import evaluate
from agent.llm import MockLLM
from agent.runner import REPO
from shop_api.bugs import BUGS
from shop_api.export_openapi import OUTPUT
from ui import data, jobs


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    """채점한 실행 하나와 중간에 멈춘 폴더 하나."""
    root = tmp_path_factory.mktemp("runs")
    evaluate(MockLLM(), OUTPUT, root / "scored")
    (root / "stopped").mkdir()
    return root


def test_list_runs_skips_unfinished(runs):
    found = data.list_runs(runs)
    assert [r.path.name for r in found] == ["scored"]
    assert "채점" in found[0].label


def test_code_of_one_test(runs):
    run = data.list_runs(runs)[0]
    code = data.test_code(run, "signup", "test_signup_04")
    assert code.startswith("def test_signup_04")
    assert "test_signup_03" not in code
    assert data.test_code(run, "signup", "test_no_such") == ""


def test_old_scores_without_holdout_bugs():
    scores = {"found": 3, "bug_count": 5, "model": "x", "llm_seconds": 30, "false_alarms": 1,
              "judged": 2, "code_ok": 3, "total": 4, "covered": 1, "endpoint_count": 9,
              "counts": {"실행 오류": 1}, "bugs": {"duplicate-signup": {"found": True}}}  # fmt: skip
    row = data.score_row(scores, "")
    assert row["발견율 (기본)"] == "3/5 (60%)"
    assert row["발견율 (검증)"] == "재지 않음"
    marks = {r["심은 버그"]: r["x"] for r in data.bug_rows({"x": scores})}
    assert marks["duplicate-signup"] == "O"
    assert marks["cart-not-cleared"] == ""


def test_committed_records_are_consistent():
    records = data.list_records(REPO / "results")
    assert len(records) >= 2
    for r in records:
        assert r["bugs"].keys() <= BUGS.keys()
        marks = sum(b["found"] for b in r["bugs"].values())
        assert marks == sum(n for n, _ in data.found_by_group(r).values())
        assert sum(r["counts"].values()) == r["total"]


def wait(job, seconds=60):
    deadline = time.monotonic() + seconds
    while job.running and time.monotonic() < deadline:
        time.sleep(0.1)


def test_job_runs_agent_with_bugs(tmp_path):
    job = jobs.start(tmp_path, REPO, "mock", "http://127.0.0.1:9", ["duplicate-signup"])
    wait(job)
    assert job.succeeded, job.output()
    summary = json.loads((job.run_dir / "result.json").read_text(encoding="utf-8"))
    assert summary["bugs"] == ["duplicate-signup"]
    assert summary["counts"]["FAIL"] == 1


def test_job_can_be_stopped(tmp_path):
    job = jobs.start(tmp_path, REPO, "mock", "http://127.0.0.1:9", None)
    time.sleep(1)
    job.stop()
    assert not job.running
    assert not job.succeeded
    assert data.list_runs(tmp_path) == []


def test_missing_ollama_is_reported(tmp_path):
    assert data.ollama_models("http://127.0.0.1:9") is None
    job = jobs.start(tmp_path, REPO, "x", "http://127.0.0.1:9", [])
    wait(job)
    assert not job.succeeded
    assert "연결할 수 없습니다" in job.output()


@pytest.mark.parametrize("page", ["result_page", "run_page", "compare_page"])
@pytest.mark.parametrize("empty", [True, False])
def test_pages_open_without_error(runs, tmp_path, monkeypatch, page, empty):
    monkeypatch.setenv("AGENT_RUNS_DIR", str(tmp_path if empty else runs))
    monkeypatch.setenv("AGENT_OLLAMA_URL", "http://127.0.0.1:9")
    source = (REPO / "ui" / "app.py").read_text(encoding="utf-8")
    body = source[: source.index("st.set_page_config")]
    body = body.replace("Path(__file__).resolve().parent.parent", f"Path({str(REPO)!r})")
    app = AppTest.from_string(body + f"\n{page}()\n", default_timeout=20).run()
    assert not app.exception
    assert app.header
