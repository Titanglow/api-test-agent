"""python -m shop_api [--port 8000]: 내 PC에서만 접속되는 서버를 켠다."""

import argparse

import uvicorn

from .app import create_app

parser = argparse.ArgumentParser(prog="python -m shop_api")
parser.add_argument("--port", type=int, default=8000)
args = parser.parse_args()

uvicorn.run(create_app(), host="127.0.0.1", port=args.port)
