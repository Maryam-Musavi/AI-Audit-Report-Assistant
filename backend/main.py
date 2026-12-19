"""API محلی دستیار گزارش حسابرسی: بارگذاری گزارش، جست‌وجوی شواهد، پاسخ مستند و شاخص‌های مالی."""

import json
import logging
import threading
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import pymupdf
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from backend import config
from backend.paths import EXCEL_PATH, GENERATED, PDF_PATH, ROOT
from backend.services import analysis_service
from backend.services.answer_service import (
    INSUFFICIENT,
    OllamaError,
    answer_with_check,
    citation,
    ensure_mentions,
    fit_evidence,
)
from backend.services.document_service import KnowledgeBase, is_investment_question

log = logging.getLogger("audit_assistant")
FRONTEND = ROOT / "frontend"
LOG_PATH = GENERATED / "logs" / "requests.jsonl"
MAX_FILE_BYTES = 10 * 1024 * 1024
DISCLAIMER = ("این تحلیل آموزشی و صرفاً بر اساس اسناد بارگذاری‌شده است و توصیهٔ سرمایه‌گذاری نیست؛ "
              "ارقام مهم را با گزارش اصلی تطبیق دهید و تصمیم نهایی را با بررسی کامل و قضاوت حرفه‌ای بگیرید.")

kb = KnowledgeBase()


@asynccontextmanager
async def lifespan(_app):
    if config.PRELOAD_SAMPLE and not kb.loaded:
        try:
            _load(PDF_PATH, EXCEL_PATH)
        except Exception:  # pragma: no cover
            log.exception("Sample preload failed")
    yield


app = FastAPI(title="AI Audit Report Assistant", lifespan=lifespan)
_load_lock = threading.Lock()


class SearchRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


# ---------------------------------------------------------------- کمکی

def _record(event, **fields):
    """ثبت فراداده (نه متن گزارش یا سؤال) برای پایش زمان، خطا و مصرف توکن."""
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "event": event, **fields}
        with LOG_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:  # pragma: no cover
        log.exception("Could not write request log")


def _safe_name(upload):
    return (upload.filename or "").replace("\\", "/").split("/")[-1]


def _read_limited(upload, label):
    content = upload.file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail=f"{label} must be at most 10 MB.")
    return content


def _validate_pdf(upload):
    name = _safe_name(upload)
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Select a PDF file.")
    content = _read_limited(upload, "PDF")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=400, detail="The file is not a valid PDF.")
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            if document.needs_pass:
                raise HTTPException(status_code=422, detail="Password-protected PDFs are not supported.")
    except (pymupdf.FileDataError, pymupdf.EmptyFileError, RuntimeError, ValueError):
        raise HTTPException(status_code=422,
                            detail="PDF cannot be read or contains no extractable text.") from None
    return name, content


def _validate_excel(upload):
    name = _safe_name(upload)
    if not name.lower().endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=400, detail="Select an Excel file (.xlsx or .xls).")
    content = _read_limited(upload, "Excel file")
    if not (content.startswith(b"PK") or content.startswith(b"\xd0\xcf\x11\xe0")):
        raise HTTPException(status_code=400, detail="The file is not a valid Excel workbook.")
    return name, content


def _load(pdf_path=None, excel_path=None, pdf_name=None, excel_name=None):
    started = time.perf_counter()
    with _load_lock:
        try:
            info = kb.load(pdf_path, excel_path, pdf_name, excel_name)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        except (AssertionError, KeyError, IndexError) as exc:
            raise HTTPException(status_code=422, detail=f"File structure is not supported: {exc}") from None
    _record("load", seconds=round(time.perf_counter() - started, 2),
            chunks=info["chunk_count"], tables=info["table_count"], semantic=info["semantic_search"])
    return info


def _require_document(question):
    if not question.strip():
        raise HTTPException(status_code=422, detail="Question must not be blank.")
    if not kb.loaded:
        raise HTTPException(status_code=400, detail="Upload a PDF first.")


def _public(evidence):
    return [{**e, "citation": citation(e)} for e in evidence]


# ---------------------------------------------------------------- مسیرها

@app.get("/health")
def health():
    ollama = False
    try:
        ollama = httpx.get(f"{config.OLLAMA_URL}/api/version", timeout=2).status_code == 200
    except httpx.HTTPError:
        pass
    return {
        "status": "ok",
        "document_loaded": kb.loaded,
        "document": kb.info() if kb.loaded else None,
        "model": config.OLLAMA_MODEL,
        "embedding_model": config.OLLAMA_EMBED_MODEL if config.USE_EMBEDDINGS else None,
        "ollama_available": ollama,
    }


@app.post("/documents")
def upload_document(file: UploadFile | None = File(None), tables: UploadFile | None = File(None)):
    """PDF گزارش حسابرسی و/یا فایل Excel صورت‌های مالی کدال را بارگذاری می‌کند."""
    if file is None and tables is None:
        raise HTTPException(status_code=400, detail="Select a PDF file.")
    pdf = _validate_pdf(file) if file is not None else None
    excel = _validate_excel(tables) if tables is not None else None

    with TemporaryDirectory(dir=GENERATED) as directory:
        pdf_path = excel_path = None
        if pdf:
            pdf_path = Path(directory) / "upload.pdf"
            pdf_path.write_bytes(pdf[1])
        if excel:
            excel_path = Path(directory) / ("upload" + Path(excel[0]).suffix.lower())
            excel_path.write_bytes(excel[1])
        try:
            info = _load(pdf_path, excel_path, pdf and pdf[0], excel and excel[0])
        except HTTPException as exc:
            if exc.status_code == 422 and pdf and not excel:
                raise HTTPException(status_code=422,
                                    detail="PDF cannot be read or contains no extractable text.") from None
            raise
    return {"filename": info["pdf"] or info["excel"], **info}


@app.post("/documents/sample")
def load_sample():
    """گزارش نمونهٔ پروژه (پالایش نفت بندرعباس) را بارگذاری می‌کند."""
    return _load(PDF_PATH, EXCEL_PATH)


@app.post("/search")
def search(request: SearchRequest):
    _require_document(request.question)
    return {"evidence": _public(kb.search(request.question, top_k=request.top_k))}


@app.post("/chat")
def chat(request: SearchRequest):
    _require_document(request.question)
    started = time.perf_counter()
    evidence = kb.search(request.question, top_k=request.top_k)
    facts = kb.facts()
    investment = is_investment_question(request.question)

    if not evidence and not facts:
        _record("chat", evidence=0, answered=False, seconds=round(time.perf_counter() - started, 2))
        return {"answer": INSUFFICIENT, "evidence": [], "unverified_numbers": [], "usage": None,
                "investment_question": investment, "disclaimer": DISCLAIMER if investment else None}

    evidence = fit_evidence(evidence, facts)
    try:
        answer, usage, unverified = answer_with_check(request.question, evidence, facts)
    except OllamaError as exc:
        _record("chat_error", error=str(exc), seconds=round(time.perf_counter() - started, 2))
        raise HTTPException(
            status_code=502,
            detail="Ollama پاسخ قابل استفاده‌ای نداد. مطمئن شوید Ollama اجرا است و مدل "
                   f"{config.OLLAMA_MODEL} نصب شده است.",
        ) from exc

    answer = ensure_mentions(answer, kb.required_mentions(request.question))
    _record("chat", evidence=len(evidence), answered=INSUFFICIENT not in answer,
            unverified=len(unverified), investment=investment,
            seconds=round(time.perf_counter() - started, 2), **usage)
    return {
        "answer": answer,
        "evidence": _public(evidence),
        "unverified_numbers": unverified,
        "usage": usage,
        "investment_question": investment,
        "disclaimer": DISCLAIMER if investment else None,
    }


@app.get("/analysis")
def analysis():
    """شاخص‌های مالی محاسبه‌شده با کد، نقاط قوت/ضعف و نظر حسابرس."""
    if not kb.loaded:
        raise HTTPException(status_code=400, detail="Upload a PDF first.")
    return {
        "analysis": kb.analysis,
        "audit": kb.audit,
        "summary": analysis_service.summary(kb.analysis, kb.audit),
        "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------- رابط وب

if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND), name="static")

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(FRONTEND / "index.html")

