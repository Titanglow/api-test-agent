"""python -m agent [--bugs all | 이름 ...]: 테스트를 만들고 실행해 리포트를 남긴다."""

import argparse
from datetime import datetime
from pathlib import Path

from shop_api.bugs import BUGS

from .graph import run_agent
from .llm import MockLLM
from .report import ratio
from .runner import REPO

parser = argparse.ArgumentParser(prog="python -m agent")
parser.add_argument("--spec", type=Path, default=REPO / "openapi" / "openapi.json")
parser.add_argument(
    "--bugs",
    nargs="+",
    choices=["all", *BUGS],
    default=[],
    metavar="NAME",
    help="테스트 대상 서버에 켤 버그. all 또는 이름. 에이전트에는 알려 주지 않는다.",
)
parser.add_argument("--out", type=Path, help="결과 폴더 (기본: runs/날짜-시각)")
args = parser.parse_args()
bugs = list(BUGS) if "all" in args.bugs else args.bugs
run_dir = args.out or REPO / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
if run_dir.exists():
    parser.error(f"이미 있는 폴더입니다: {run_dir}")

summary = run_agent(MockLLM(), args.spec, run_dir, bugs)

print("모델: mock (미리 적어 둔 답, LLM 성능 아님)")
print(" / ".join(f"{name} {count}" for name, count in summary["counts"].items()))
print(f"코드 생성 성공률: {ratio(summary['code_ok'], summary['total'])}")
print(f"엔드포인트 커버리지: {ratio(summary['covered'], summary['endpoint_count'])}")
print(f"리포트: {run_dir / 'report.md'}")
