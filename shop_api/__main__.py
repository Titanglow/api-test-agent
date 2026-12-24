"""python -m shop_api [--port 8000] [--bugs all | 이름 ...]

내 PC에서만 접속되는 서버를 켠다. --bugs가 없으면 정상 버전이다.
"""

import argparse

import uvicorn

from .app import create_app
from .bugs import BUGS

parser = argparse.ArgumentParser(prog="python -m shop_api")
parser.add_argument("--port", type=int, default=8000)
parser.add_argument(
    "--bugs",
    nargs="+",
    choices=["all", *BUGS],
    default=[],
    metavar="NAME",
    help="켤 버그. all 또는 다음 중 여러 개: " + ", ".join(BUGS),
)
args = parser.parse_args()
bugs = list(BUGS) if "all" in args.bugs else args.bugs

print(f"켜진 버그: {', '.join(bugs) or '없음 (정상 버전)'}", flush=True)
uvicorn.run(create_app(bugs), host="127.0.0.1", port=args.port)
