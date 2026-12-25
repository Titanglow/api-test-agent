import os
import subprocess
import sys

import pytest

from agent.evaluate import evaluate
from agent.llm import LLMError, MockLLM
from shop_api.export_openapi import OUTPUT


def test_mock_scores(tmp_path):
    scores = evaluate(MockLLM(), OUTPUT, tmp_path / "run")
    assert scores["found"] == {"기본": [8, 10], "검증": [4, 5]}
    assert (scores["false_alarms"], scores["judged"]) == (0, 32)
    assert {bug: r["tests"] for bug, r in scores["bugs"].items()} == {
        "duplicate-signup": ["test_signup_04"],
        "max-price-exclusive": ["test_list_products_02"],
        "cart-total-ignores-quantity": ["test_get_cart_02"],
        "stock-not-reduced": ["test_create_order_02"],
        "order-visible-to-others": ["test_get_order_03"],
        "price-range-not-checked": ["test_list_products_04"],
        "last-stock-rejected": [],
        "total-counts-page-only": [],
        "cart-not-cleared": ["test_create_order_03"],
        "wrong-password-accepted": ["test_login_02"],
        "missing-cart-item-deleted": ["test_remove_cart_item_02"],
        "min-password-rejected": ["test_signup_02"],
        "order-total-first-item-only": [],
        "cart-quantity-replaced": ["test_add_cart_item_02"],
        "cart-open-without-login": ["test_get_cart_03"],
    }
    text = (tmp_path / "run" / "evaluation.md").read_text(encoding="utf-8")
    assert "LLM의 성능이 아닙니다" in text


class WrongLLM(MockLLM):
    """중복 가입을 항상 틀리게 확인한다. 정상 버전에서도 FAIL이므로 발견으로 치면 안 된다."""

    name = "wrong"

    def ask(self, kind, endpoint_id, attempt, prompt, schema=None):
        if endpoint_id != "signup":
            raise LLMError("답 없음")
        text = super().ask(kind, endpoint_id, attempt, prompt)
        return text.replace('assert "detail" in r.json()', 'assert "error" in r.json()')


def test_wrong_test_is_a_false_alarm_not_a_discovery(tmp_path):
    scores = evaluate(WrongLLM(), OUTPUT, tmp_path / "run")
    assert (scores["false_alarms"], scores["judged"]) == (1, 4)
    # signup_02(8자 비밀번호)는 맞는 테스트라 min-password-rejected는 찾는다.
    assert scores["found"] == {"기본": [0, 10], "검증": [1, 5]}


def test_no_usable_answers(tmp_path):
    class Silent(MockLLM):
        def ask(self, *args, **kwargs):
            raise LLMError("답 없음")

    scores = evaluate(Silent(), OUTPUT, tmp_path / "run")
    assert (scores["judged"], scores["covered"]) == (0, 0)
    assert scores["found"] == {"기본": [0, 10], "검증": [0, 5]}


@pytest.mark.parametrize("module", ["agent", "agent.evaluate"])
def test_missing_ollama_stops_with_a_message(module):
    command = [sys.executable, "-m", module, "--model", "x", "--ollama-url", "http://127.0.0.1:9"]
    r = subprocess.run(command, capture_output=True, text=True, encoding="utf-8",
                       env={**os.environ, "PYTHONUTF8": "1"})  # fmt: skip
    assert r.returncode != 0
    assert "연결할 수 없습니다" in r.stderr
    assert "Traceback" not in r.stderr
