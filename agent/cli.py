"""명령줄에서 함께 쓰는 옵션."""

import argparse
import os
from datetime import datetime
from pathlib import Path

from .llm import LLM, LLMError, MockLLM, OllamaLLM
from .runner import REPO


def add_common_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--spec", type=Path, default=REPO / "openapi" / "openapi.json")
    parser.add_argument(
        "--model",
        default=os.environ.get("AGENT_MODEL", "mock"),
        help="mock 또는 Ollama 모델 이름 (기본: %(default)s)",
    )
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("AGENT_OLLAMA_URL", "http://127.0.0.1:11434"),
    )
    parser.add_argument("--out", type=Path, help="결과 폴더 (기본: runs/날짜-시각)")


def open_run_dir(parser: argparse.ArgumentParser, out: Path | None) -> Path:
    run_dir = out or REPO / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    if run_dir.exists():
        parser.error(f"이미 있는 폴더입니다: {run_dir}")
    return run_dir


def open_llm(model: str, url: str) -> LLM:
    if model == "mock":
        print("모델: mock (미리 적어 둔 답, LLM 성능 아님)")
        return MockLLM()
    llm = OllamaLLM(model, url)
    try:
        llm.check()
    except LLMError as e:
        raise SystemExit(f"오류: {e}") from None
    print(f"모델: {model}", flush=True)
    return llm
