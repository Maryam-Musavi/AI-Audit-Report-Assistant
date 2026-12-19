import pymupdf
import pytest
from fastapi.testclient import TestClient

from backend import config
from backend.main import app, kb


@pytest.fixture(autouse=True)
def clear_document(monkeypatch):
    monkeypatch.setattr(config, "USE_EMBEDDINGS", False)
    kb.clear()
    yield
    kb.clear()


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def pdf_bytes():
    document = pymupdf.open()
    page = document.new_page()
    page.insert_text((72, 72), "Audit revenue 123456")
    content = document.tobytes()
    document.close()
    return content


def test_upload_and_search(client, pdf_bytes):
    assert client.get("/health").json()["document_loaded"] is False
    response = client.post("/documents", files={"file": ("report.pdf", pdf_bytes, "application/pdf")})
    assert response.status_code == 200
    assert response.json()["filename"] == "report.pdf"
    assert client.get("/health").json()["document_loaded"] is True
    result = client.post("/search", json={"question": "revenue"}).json()["evidence"]
    assert len(result) == 1
    assert result[0]["source"] == "report.pdf"
    assert result[0]["page_number"] == 1
    assert "123456" in result[0]["text"]
    assert result[0]["citation"] == "report.pdf — صفحه 1"
    assert client.post("/search", json={"question": "missing"}).json()["evidence"] == []


def test_validation_and_failed_upload_preserves_document(client, pdf_bytes):
    assert client.post("/search", json={"question": "revenue"}).status_code == 400
    assert client.post("/documents", files={"file": ("report.pdf", pdf_bytes)}).status_code == 200
    assert client.post("/documents", files={"file": ("fake.pdf", b"not a PDF")}).status_code == 400
    assert client.post("/documents", files={"file": ("fake.pdf", b"%PDF-invalid")}).status_code == 422
    assert client.post("/documents", files={"file": ("report.txt", pdf_bytes)}).status_code == 400
    assert client.post("/documents", files={"tables": ("t.xlsx", b"not excel")}).status_code == 400
    assert client.post("/documents").status_code == 400
    assert client.post("/search", json={"question": "   "}).status_code == 422
    assert client.post("/search", json={"question": "revenue", "top_k": 0}).status_code == 422
    assert client.post("/search", json={"question": "revenue"}).json()["evidence"]


def test_pdf_without_text_is_rejected(client):
    document = pymupdf.open()
    document.new_page()
    content = document.tobytes()
    document.close()
    assert client.post("/documents", files={"file": ("blank.pdf", content)}).status_code == 422


def test_upload_size_limit(client):
    content = b"%PDF-" + b"a" * (10 * 1024 * 1024)
    assert client.post("/documents", files={"file": ("large.pdf", content)}).status_code == 413


def test_frontend_is_served(client):
    response = client.get("/")
    assert response.status_code == 200
    assert "دستیار" in response.text
    assert client.get("/static/js/app.js").status_code == 200


def test_sample_load_and_analysis(client):
    info = client.post("/documents/sample").json()
    assert info["pdf"] == "seo-codal-report.pdf"
    assert info["excel"] == "Table.xlsx"
    assert info["table_count"] > 30

    data = client.get("/analysis").json()
    indicators = {i["key"]: i for i in data["analysis"]["indicators"]}
    assert indicators["debt_ratio"]["value"] == pytest.approx(449264642 / 1093440777, abs=1e-4)
    assert data["audit"]["opinion"]["type"] == "مشروط"
    assert data["summary"]["weaknesses"]

    evidence = client.post("/search", json={"question": "درصد مالکیت شرکت‌های سرمایه‌پذیر"}).json()["evidence"]
    assert any(e.get("kind") == "table" and "سرمایه‌پذیر" in e["title"] for e in evidence)
