"""Ollama 연결부를 가짜 응답으로 확인한다. 실제 Ollama는 필요 없다."""

import json
import os

import httpx
import pytest

from agent.cases import MAX_CASES, answer_schema
from agent.llm import LLMError, OllamaLLM, RecordingLLM
from agent.prompts import cases_prompt
from agent.spec import checklist, describe, load_endpoints
from shop_api.export_openapi import OUTPUT

ENDPOINTS = {e.id: e for e in load_endpoints(OUTPUT)}


def ollama(handler):
    return OllamaLLM("tiny", "http://127.0.0.1:11434", transport=httpx.MockTransport(handler))


def answer(content="ok", **extra):
    return httpx.Response(200, json={"message": {"content": content}, **extra})


def test_request_uses_model_and_schema():
    sent = []

    def handler(request):
        sent.append((request.url.path, json.loads(request.content)))
        return answer()

    assert ollama(handler).ask("cases", "x", 1, "질문", {"type": "object"}) == "ok"
    path, body = sent[0]
    assert path == "/api/chat"
    assert (body["model"], body["stream"], body["format"]) == ("tiny", False, {"type": "object"})
    assert body["messages"][0]["content"] == "질문"


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (httpx.Response(500, text="out of memory"), "out of memory"),
        (httpx.Response(200, text="<html>"), "읽을 수 없음"),
        (httpx.Response(200, json={}), "읽을 수 없음"),
        (answer("  "), "빈 답변"),
        (answer("반쪽", done_reason="length"), "잘림"),
        (answer("반쪽", prompt_eval_count=8000, eval_count=4288), "잘림"),
    ],
)
def test_bad_answers_become_errors(response, reason):
    with pytest.raises(LLMError, match=reason):
        ollama(lambda request: response).ask("code", "x", 1, "질문")


def test_only_retries_raise_the_temperature():
    sent = []

    def handler(request):
        sent.append(json.loads(request.content)["options"]["temperature"])
        return answer()

    for attempt in (1, 2):
        ollama(handler).ask("code", "x", attempt, "질문")
    assert sent[0] == 0
    assert sent[1] > 0


def test_prompts_share_a_long_prefix_for_caching():
    endpoints = list(ENDPOINTS.values())
    a, b = (cases_prompt(e, endpoints) for e in endpoints[:2])
    shared = len(os.path.commonprefix([a, b]))
    assert shared > 0.7 * len(a)


def test_timeout_becomes_error():
    def handler(request):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(LLMError, match="시간 초과"):
        ollama(handler).ask("code", "x", 1, "질문")


def test_check_explains_what_is_missing():
    def refuse(request):
        raise httpx.ConnectError("refused")

    with pytest.raises(LLMError, match="연결할 수 없습니다"):
        ollama(refuse).check()
    with pytest.raises(LLMError, match="ollama pull tiny"):
        ollama(lambda request: httpx.Response(404)).check()
    ollama(lambda request: httpx.Response(200, json={})).check()


def test_recorder_keeps_answers_and_errors(tmp_path):
    replies = iter([answer("하나"), httpx.Response(500, text="고장")])
    path = tmp_path / "llm.jsonl"
    llm = RecordingLLM(ollama(lambda request: next(replies)), path)
    llm.ask("cases", "x", 1, "질문")
    with pytest.raises(LLMError):
        llm.ask("code", "x", 1, "질문")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["answer"] == "하나"
    assert "고장" in rows[1]["error"]


def test_description_keeps_rules_and_limits():
    signup = describe(ENDPOINTS["signup"])
    for text in ("최소 길이 8", "최대 길이 64", "응답 409 이미 가입된 이메일", "다른 필드는 거절"):
        assert text in signup
    products = describe(ENDPOINTS["list_products"])
    for text in ("max_price", "이 값 이하", "최소 0", "최대 50", "기본값 10", "선택"):
        assert text in products
    assert "로그인 필요" in describe(ENDPOINTS["get_cart"])
    assert "재고가 줄고 장바구니가 비워진다" in describe(ENDPOINTS["create_order"])
    assert "다른 사람의 주문" in describe(ENDPOINTS["get_order"])


def test_checklist_lists_every_rule_in_the_spec():
    order = " / ".join(checklist(ENDPOINTS["create_order"]))
    for text in ("재고가 줄고", "모든 line_total의 합", "최소 길이 5", "오류 400: 장바구니가 비어"):
        assert text in order
    assert [x for x in checklist(ENDPOINTS["get_order"]) if "404" in x] == [
        "오류 404: 없는 주문",
        "오류 404: 다른 사람의 주문",
    ]
    products = checklist(ENDPOINTS["list_products"])
    assert sum(x.startswith("범위 조건") for x in products) == 2
    assert "입력값 경계: max_price: integer 또는 null (최소 0, 이 값 이하)" in products
    assert all(len(checklist(e)) <= MAX_CASES for e in ENDPOINTS.values())


def test_prompt_is_short_enough_for_small_models():
    prompt = cases_prompt(ENDPOINTS["create_order"], list(ENDPOINTS.values()))
    assert len(prompt) < 6000


def test_answer_schema_allows_only_documented_statuses():
    schema = answer_schema(ENDPOINTS["get_cart"])
    item = schema["properties"]["cases"]["items"]
    assert item["properties"]["expected_status"] == {"enum": [200, 401]}
