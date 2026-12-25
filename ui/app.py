"""streamlit run ui/app.py"""

import os
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

REPO = Path(__file__).resolve().parent.parent
if str(REPO) not in sys.path:  # streamlit은 ui/ 폴더만 경로에 넣는다
    sys.path.insert(0, str(REPO))

from agent.report import KINDS, ratio  # noqa: E402
from shop_api.bugs import BUGS  # noqa: E402
from ui import data, jobs  # noqa: E402

RUNS = Path(os.environ.get("AGENT_RUNS_DIR", REPO / "runs"))
OLLAMA_URL = os.environ.get("AGENT_OLLAMA_URL", "http://127.0.0.1:11434")
MOCK_NOTE = "Mock 모드는 미리 적어 둔 답을 쓰므로 이 수치는 LLM의 성능이 아닙니다."


@st.cache_resource
def shared() -> dict[str, jobs.Job]:
    """브라우저를 새로고침해도 진행 중인 실행을 잃지 않게 서버에 둔다."""
    return {}


def run_page() -> None:
    st.header("실행")
    job = shared().get("job")
    busy = job is not None and job.running

    models = data.ollama_models(OLLAMA_URL)
    if models is None:
        st.info(
            f"Ollama에 연결할 수 없어 Mock 모드만 고를 수 있습니다. ({OLLAMA_URL})",
            icon=":material/info:",
        )
    model = st.selectbox(
        "모델",
        ["mock", *(models or [])],
        format_func=lambda m: "mock (LLM 없이 흐름만 확인)" if m == "mock" else m,
        disabled=busy,
    )
    mode = st.radio(
        "할 일",
        ["실행", "채점"],
        captions=[
            "테스트를 만들어 서버 하나에 돌리고 리포트를 봅니다.",
            "정상 버전과 버그를 하나씩 켠 버전에 모두 돌려 발견율을 잽니다.",
        ],
        disabled=busy,
    )
    bugs: list[str] | None = None
    if mode == "실행":
        bugs = st.multiselect(
            "서버에 켤 버그 (비우면 정상 버전)",
            list(BUGS),
            format_func=lambda b: f"{b} · {BUGS[b].actual}",
            placeholder="정상 버전",
            help="에이전트에는 어떤 버그를 켰는지 알려 주지 않습니다.",
            disabled=busy,
        )
    if st.button("시작", type="primary", disabled=busy):
        shared()["job"] = jobs.start(RUNS, REPO, model, OLLAMA_URL, bugs)
        st.rerun()
    if job:
        st.divider()
        show_job()


@st.fragment(run_every=1.5)
def show_job() -> None:
    job = shared()["job"]
    if job.running:
        seconds = int((datetime.now() - job.started).total_seconds())
        st.subheader(f"{job.title} 중 · {seconds // 60}분 {seconds % 60}초")
        if st.button("멈추기"):
            job.stop()
            st.rerun()
    elif st.session_state.get("shown") != job.run_dir:
        # 끝난 것을 처음 본 순간 화면 전체를 다시 그려 시작 버튼을 되살린다.
        st.session_state.shown = job.run_dir
        st.rerun()
    elif job.stopped:
        st.warning(f"{job.title}을 멈췄습니다. 결과는 저장되지 않았습니다.")
    elif job.succeeded:
        st.success(f"{job.title}이 끝났습니다. '결과' 화면에서 볼 수 있습니다.")
    else:
        st.error(f"{job.title}이 오류로 끝났습니다. 아래 내용을 확인하세요.")
    st.code(job.output() or "시작하는 중...", language=None)


def result_page() -> None:
    st.header("결과")
    runs = data.list_runs(RUNS)
    if not runs:
        st.info("아직 결과가 없습니다. '실행' 화면에서 mock으로 한 번 돌려 보세요.")
        return
    by_path = {str(r.path): r for r in runs}
    run = by_path[
        st.selectbox("실행 기록", list(by_path), format_func=lambda p: by_path[p].label)
    ]
    summary = run.summary
    if summary["llm"] == "mock":
        st.caption(MOCK_NOTE)
    bugs = summary["bugs"]
    if run.scores:
        st.write("정상 버전에 돌린 결과입니다. 버그를 켠 결과는 '비교' 화면에 있습니다.")
    else:
        st.write(f"테스트 대상: {'버그 ' + ', '.join(bugs) if bugs else '정상 버전'}")

    counts = summary["counts"]
    for column, (name, count) in zip(st.columns(len(counts)), counts.items(), strict=True):
        column.metric(name, count)
    left, right = st.columns(2)
    left.metric("코드 생성 성공률", ratio(summary["code_ok"], summary["total"]))
    right.metric("엔드포인트 커버리지", ratio(summary["covered"], summary["endpoint_count"]))

    st.subheader("엔드포인트별")
    st.dataframe(
        [
            {"엔드포인트": e["label"]}
            | {s: sum(r["status"] == s for r in e["results"]) for s in counts}
            | {"코드 재생성": "1회" if e["regenerated"] else ""}
            for e in summary["endpoints"]
        ],
        hide_index=True,
        width="stretch",
    )

    st.subheader("테스트")
    present = [s for s in counts if counts[s]]
    default = [s for s in present if s != "PASS"] or present
    chosen = st.pills(
        "보여 줄 결과", present, default=default, selection_mode="multi", key=f"s-{run.path}"
    )
    for e in summary["endpoints"]:
        for r in e["results"]:
            if r["status"] in chosen:
                show_case(run, e, r)
    if dropped := [(e["label"], p) for e in summary["endpoints"] for p in e["case_problems"]]:
        st.subheader("버린 TC")
        st.dataframe(
            [{"엔드포인트": label, "이유": p} for label, p in dropped],
            hide_index=True,
            width="stretch",
        )


def show_case(run: data.Run, endpoint: dict, result: dict) -> None:
    # LLM이 쓴 글은 st.text로 보여 준다. 마크다운으로 해석하면 내용이 바뀌어 보일 수 있다.
    with st.expander(f"{result['status']} · {endpoint['label']} · test\\_{result['id']}"):
        st.text(f"{result['title']} ({KINDS[result['kind']]})\n{result['steps']}")
        if result["message"]:
            st.caption("이유" if result["status"] == "생성 실패" else "실패 내용")
            st.code(result["message"], language=None)
        if result["explanation"]:
            st.caption("원인 설명 (LLM 추정이라 틀릴 수 있음)")
            st.text(result["explanation"])
        if code := data.test_code(run, endpoint["id"], f"test_{result['id']}"):
            st.caption("테스트 코드")
            st.code(code, language="python")


def compare_page() -> None:
    st.header("비교")
    measured: list[tuple[str, dict, str]] = []
    for record in data.list_records(REPO / "results"):
        info = record["record"]
        source = f"기록 {info['date']}, {info['pc']}"
        measured.append((record["model"], record, source))
    for run in data.list_runs(RUNS):
        if run.scores:
            measured.append((run.scores["model"], run.scores, f"내 실행 {run.path.name}"))
    if not measured:
        st.info("아직 채점한 결과가 없습니다. '실행' 화면에서 '채점'을 골라 주세요.")
        return
    labels = [f"{model} · {source}" for model, _, source in measured]
    chosen = st.multiselect(
        "비교할 측정", labels, default=labels[:4], placeholder="측정을 고르세요"
    )
    picked = [m for label, m in zip(labels, measured, strict=True) if label in chosen]
    if not picked:
        st.info("비교할 측정을 하나 이상 골라 주세요.")
        return
    if any(model == "mock" for model, _, _ in picked):
        st.caption(MOCK_NOTE)

    st.subheader("지표")
    st.dataframe(
        [data.score_row(scores, source) for _, scores, source in picked],
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "기본: 지시문을 고칠 때 쓴 버그. 검증: 지시문을 고친 뒤 심은 버그. "
        "묶음은 측정한 때의 구분이라 예전 측정은 버그 수가 다릅니다. "
        "오신고율은 PASS나 FAIL이 나온 테스트 중 정상 버전에서 FAIL이 난 비율입니다. "
        "실행 오류가 많으면 판정하지 못한 테스트가 많다는 뜻이므로 함께 보세요."
    )

    st.subheader("찾은 버그")
    columns: dict[str, dict] = {}
    for model, scores, _ in picked:
        same = sum(name.split(" #")[0] == model for name in columns)
        columns[f"{model} #{same + 1}" if same else model] = scores
    st.dataframe(data.bug_rows(columns), hide_index=True, width="stretch", height="content")
    st.caption("같은 모델을 여러 번 쟀으면 위 지표 표의 순서대로 #2, #3을 붙입니다. "
        "빈칸은 측정할 때 없던 버그이고, 묶음은 지금 기준입니다.")


st.set_page_config(page_title="API 테스트 에이전트", layout="wide")
st.navigation(
    [
        st.Page(result_page, title="결과", icon=":material/fact_check:", url_path="result"),
        st.Page(run_page, title="실행", icon=":material/play_arrow:", url_path="run"),
        st.Page(compare_page, title="비교", icon=":material/table_chart:", url_path="compare"),
    ]
).run()
