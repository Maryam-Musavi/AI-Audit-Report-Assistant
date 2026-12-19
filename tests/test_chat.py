import pymupdf
import pytest
from fastapi.testclient import TestClient

import backend.main as main
from backend import config
from backend.services import answer_service
from backend.services.answer_service import INSUFFICIENT, OllamaError


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(config, "USE_EMBEDDINGS", False)
    main.kb.clear()
    yield
    main.kb.clear()


@pytest.fixture
def client():
    return TestClient(main.app)


def _upload(client, text="Audit revenue 123456"):
    document = pymupdf.open()
    document.new_page().insert_text((72, 72), text)
    content = document.tobytes()
    document.close()
    assert client.post("/documents", files={"file": ("report.pdf", content)}).status_code == 200


def test_chat_requires_document(client):
    assert client.post("/chat", json={"question": "revenue"}).status_code == 400
    assert client.post("/chat", json={"question": "  "}).status_code == 422


def test_chat_returns_answer_with_evidence(client, monkeypatch):
    _upload(client)
    calls = []

    def fake_answer(question, evidence, facts="", model=None):
        calls.append((question, evidence, facts))
        return "Revenue is 123456 [شاهد 1]", {"model": "fake", "latency_seconds": 0.1,
                                               "prompt_tokens": 10, "completion_tokens": 5}

    monkeypatch.setattr(answer_service, "generate_answer", fake_answer)
    data = client.post("/chat", json={"question": "revenue"}).json()

    assert data["answer"].startswith("Revenue is 123456")
    assert data["evidence"][0]["page_number"] == 1
    assert data["unverified_numbers"] == []
    assert data["usage"]["model"] == "fake"
    assert calls[0][0] == "revenue"


def test_chat_flags_numbers_missing_from_evidence(client, monkeypatch):
    _upload(client)
    monkeypatch.setattr(answer_service, "generate_answer",
                        lambda q, e, f="", model=None: ("Revenue is 999,999", {"model": "fake"}))
    data = client.post("/chat", json={"question": "revenue"}).json()
    assert data["unverified_numbers"] == ["999999"]
    assert data["usage"]["attempts"] == 2


def test_self_correction_replaces_answer_with_unverified_number(monkeypatch):
    answers = iter([("Revenue is 999,999", {"model": "fake"}), ("Revenue is 123,456", {"model": "fake"})])
    prompts = []

    def fake(question, evidence, facts="", model=None):
        prompts.append(question)
        return next(answers)

    monkeypatch.setattr(answer_service, "generate_answer", fake)
    evidence = [{"source": "r.pdf", "page_number": 1, "text": "revenue 123456"}]
    answer, usage, unverified = answer_service.answer_with_check("revenue?", evidence)
    assert answer == "Revenue is 123,456"
    assert unverified == [] and usage["attempts"] == 2
    assert "999999" in prompts[1]


def test_chat_without_evidence_does_not_call_model(client, monkeypatch):
    _upload(client)

    def must_not_run(*args, **kwargs):
        raise AssertionError("model should not be called")

    monkeypatch.setattr(answer_service, "generate_answer", must_not_run)
    data = client.post("/chat", json={"question": "missing"}).json()
    assert data["answer"] == INSUFFICIENT
    assert data["evidence"] == []


def test_chat_reports_ollama_failure(client, monkeypatch):
    _upload(client)

    def broken(*args, **kwargs):
        raise OllamaError("down")

    monkeypatch.setattr(answer_service, "generate_answer", broken)
    assert client.post("/chat", json={"question": "revenue"}).status_code == 502


def test_investment_question_gets_disclaimer(client, monkeypatch):
    _upload(client, "Audit revenue 123456 risk")
    monkeypatch.setattr(answer_service, "generate_answer", lambda q, e, f="", model=None: ("ok", {"model": "fake"}))
    data = client.post("/chat", json={"question": "ریسک سرمایه‌گذاری در این شرکت revenue"}).json()
    assert data["investment_question"] is True
    assert data["disclaimer"]


def test_generate_answer_parses_ollama_response(monkeypatch):
    class Response:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "  پاسخ  "}, "prompt_eval_count": 3, "eval_count": 2}

    sent = {}

    def fake_post(url, json, timeout):
        sent.update(json)
        return Response()

    monkeypatch.setattr(answer_service.httpx, "post", fake_post)
    evidence = [{"source": "r.pdf", "page_number": 2, "text": "متن"}]
    answer, usage = answer_service.generate_answer("سؤال", evidence, facts="شاخص")
    assert answer == "پاسخ"
    assert usage["prompt_tokens"] == 3
    assert sent["options"]["temperature"] == 0
    user = sent["messages"][1]["content"]
    assert "[شاهد 1] r.pdf — صفحه 2" in user and "شاخص" in user


def test_generate_answer_rejects_bad_response(monkeypatch):
    class Response:
        status_code = 200

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "  "}}

    monkeypatch.setattr(answer_service.httpx, "post", lambda *a, **k: Response())
    with pytest.raises(OllamaError):
        answer_service.generate_answer("q", [])


def test_generate_answer_retries_transient_server_error(monkeypatch):
    class Response:
        def __init__(self, status):
            self.status_code = status

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": "ok"}}

    statuses = iter([500, 200])
    monkeypatch.setattr(answer_service.time, "sleep", lambda s: None)
    monkeypatch.setattr(answer_service.httpx, "post", lambda *a, **k: Response(next(statuses)))
    assert answer_service.generate_answer("q", [])[0] == "ok"


def test_fit_evidence_drops_low_ranked_chunks_beyond_budget():
    evidence = [{"text": "a" * 3000}, {"text": "b" * 3000}, {"text": "c" * 3000}]
    kept = answer_service.fit_evidence(evidence, facts="", num_ctx=3000, reserve_tokens=0)
    assert [e["text"][0] for e in kept] == ["a"]
    assert len(answer_service.fit_evidence(evidence, num_ctx=20000)) == 3
