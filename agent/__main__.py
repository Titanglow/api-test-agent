"""python -m agent [--model 이름] [--bugs all | 이름 ...]

테스트를 만들고 실행해 리포트를 남긴다. 모델을 정하지 않으면 Mock 모드다.
환경 변수 AGENT_MODEL, AGENT_OLLAMA_URL로 기본값을 바꿀 수 있다.
"""

import argparse

from shop_api.bugs import BUGS

from .cli import add_common_options, open_llm, open_run_dir
from .graph import run_agent
from .report import ratio

parser = argparse.ArgumentParser(prog="python -m agent")
add_common_options(parser)
parser.add_argument(
    "--bugs",
    nargs="+",
    choices=["all", *BUGS],
    default=[],
    metavar="NAME",
    help="테스트 대상 서버에 켤 버그. all 또는 이름. 에이전트에는 알려 주지 않는다.",
)
args = parser.parse_args()
bugs = list(BUGS) if "all" in args.bugs else args.bugs
run_dir = open_run_dir(parser, args.out)

summary = run_agent(open_llm(args.model, args.ollama_url), args.spec, run_dir, bugs)

print(" / ".join(f"{name} {count}" for name, count in summary["counts"].items()))
print(f"코드 생성 성공률: {ratio(summary['code_ok'], summary['total'])}")
print(f"엔드포인트 커버리지: {ratio(summary['covered'], summary['endpoint_count'])}")
print(f"리포트: {run_dir / 'report.md'}")
