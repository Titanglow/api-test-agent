"""python -m shop_api.export_openapi: 명세를 openapi/openapi.json에 저장한다."""

import json
from pathlib import Path

from .app import create_app

OUTPUT = Path(__file__).resolve().parent.parent / "openapi" / "openapi.json"


def render() -> str:
    return json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"저장: {OUTPUT}")
