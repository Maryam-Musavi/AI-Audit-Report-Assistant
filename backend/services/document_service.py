"""پردازش یک گزارش (PDF و در صورت وجود Excel کدال) و بازیابی شواهد با منبع."""

import logging
import re
from pathlib import Path

from backend import config
from backend.services import analysis_service, embedding_service
from backend.services.chunk_service import chunk_pages
from backend.services.pdf_service import extract_all_pages
from backend.services.retrieval_service import BM25, hybrid_search, retrieve_chunk

log = logging.getLogger(__name__)

CHUNK_SIZE = 900
CHUNK_OVERLAP = 150


def process_document(pdf_path, chunk_size=CHUNK_SIZE, overlap=0):
    """Extract a PDF into page-aware chunks for subsequent questions."""
    path = Path(pdf_path)
    pages = extract_all_pages(path)
    return _chunks_from_pages(pages, path.name, chunk_size, overlap)


def _chunks_from_pages(pages, source, chunk_size=CHUNK_SIZE, overlap=0):
    records = [
        {"source": source, "page_number": number, "text": text}
        for number, text in enumerate(pages, start=1)
    ]
    chunks = chunk_pages(records, chunk_size=chunk_size, overlap=overlap)
    if not chunks:
        raise ValueError("The PDF contains no extractable text; a text-based PDF is required.")
    for chunk in chunks:
        chunk["kind"] = "pdf"
    return chunks


def retrieve_evidence(question, chunks, top_k=3):
    """Return matching passages, or an empty list when none match."""
    return retrieve_chunk(question, chunks, top_k=top_k)


# ---------------------------------------------------------------- تشخیص نوع سؤال

_INVESTMENT = re.compile(
    r"سرمایه ?گذاری (کن|کرد|ارزش|مناسب|سودآور)|ارزش سرمایه|مناسب سرمایه|ریسک|خطر|تامین مالی جمعی|"
    r"تأمین مالی جمعی|کراد|نقاط (قوت|ضعف)|نقطه (قوت|ضعف)|سلامت مالی|وضعیت مالی|توصیه|ارزیابی|تحلیل|"
    r"قدرت|توان (بازپرداخت|پرداخت)|بازپرداخت|اعتبار|ورشکست|جذاب|خوب است|بد است|ارزنده"
)
_AUDIT_QUERIES = (
    "نوع اظهارنظر حسابرس مبانی اظهارنظر مشروط",
    "ابهام تأکید بر مطالب خاص دعاوی حقوقی",
)


def is_investment_question(question):
    return bool(_INVESTMENT.search(question.replace("‌", " ")))


class KnowledgeBase:
    """دانش یک گزارش در حافظه: قطعه‌های PDF و جدول، بردارها، شاخص‌های مالی."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.pdf_name = None
        self.excel_name = None
        self.pages = []
        self.chunks = []
        self.blocks = []
        self.analysis = None
        self.audit = None
        self.bm25 = None
        self.vectors = None
        self.embedding_model = None
        self.warnings = []

    @property
    def loaded(self):
        return bool(self.chunks)

    def load(self, pdf_path=None, excel_path=None, pdf_name=None, excel_name=None, use_embeddings=None):
        """یک گزارش را جایگزین گزارش قبلی می‌کند. حداقل یکی از PDF یا Excel لازم است."""
        if pdf_path is None and excel_path is None:
            raise ValueError("A PDF or an Excel file is required.")
        pages, chunks, blocks, warnings = [], [], [], []
        pdf_name = pdf_name or (Path(pdf_path).name if pdf_path else None)
        excel_name = excel_name or (Path(excel_path).name if excel_path else None)

        if pdf_path is not None:
            pages = extract_all_pages(pdf_path)
            chunks += _chunks_from_pages(pages, pdf_name, CHUNK_SIZE, CHUNK_OVERLAP)
        if excel_path is not None:
            from backend.services.table_service import load_excel

            blocks, table_chunks = load_excel(excel_path, excel_name)
            chunks += table_chunks
            if not table_chunks:
                warnings.append("هیچ جدولی در فایل Excel پیدا نشد.")

        analysis = analysis_service.compute_indicators(blocks) if blocks else None
        if blocks and not (analysis and analysis["indicators"]):
            warnings.append("شاخص‌های مالی از فایل Excel قابل محاسبه نبود (ساختار ناآشنا).")
        if pdf_path is None:
            warnings.append("PDF بارگذاری نشده؛ نظر حسابرس و توضیحات متنی در دسترس نیست.")
        elif excel_path is None:
            warnings.append("فایل Excel کدال بارگذاری نشده؛ ارقام جدول‌های PDF ممکن است هنگام استخراج "
                            "به‌هم ریخته باشند و شاخص‌های مالی محاسبه نمی‌شوند.")

        vectors, model = None, None
        use_embeddings = config.USE_EMBEDDINGS if use_embeddings is None else use_embeddings
        if use_embeddings:
            try:
                vectors = embedding_service.embed_texts([c["text"] for c in chunks])
                model = config.OLLAMA_EMBED_MODEL
            except embedding_service.EmbeddingError as exc:
                log.warning("Embeddings unavailable, using keyword search only: %s", exc)
                warnings.append("جست‌وجوی معنایی در دسترس نیست (Ollama/مدل embedding)؛ فقط جست‌وجوی واژه‌ای.")

        self.clear()
        self.pdf_name, self.excel_name = pdf_name, excel_name
        self.pages, self.chunks, self.blocks = pages, chunks, blocks
        self.analysis = analysis
        self.audit = analysis_service.detect_audit_opinion(pages) if pages else None
        self.bm25 = BM25([c["text"] for c in chunks])
        self.vectors, self.embedding_model = vectors, model
        self.warnings = warnings
        return self.info()

    def info(self):
        return {
            "pdf": self.pdf_name,
            "excel": self.excel_name,
            "page_count": len(self.pages),
            "chunk_count": len(self.chunks),
            "table_count": len(self.blocks),
            "semantic_search": self.vectors is not None,
            "warnings": self.warnings,
        }

    def facts(self):
        return analysis_service.facts_text(self.analysis, self.audit, self.excel_name or "Excel")

    def required_mentions(self, question):
        """مواردی که پاسخ سؤال سرمایه‌گذاری حتماً باید ذکر کند (نوع اظهارنظر حسابرس)."""
        if not is_investment_question(question) or not (self.audit and self.audit.get("opinion")):
            return []
        op = self.audit["opinion"]
        note = f"نوع اظهارنظر حسابرس «{op['type']}» است (صفحه {op['page']} PDF)"
        if self.audit.get("emphasis"):
            note += "؛ بندهای ابهام: " + "، ".join(e["title"] for e in self.audit["emphasis"])
        return [(op["type"].split()[0], note + ".")]

    def search(self, question, top_k=5):
        """شواهد مرتبط؛ برای سؤال‌های سرمایه‌گذاری بندهای نظر حسابرس هم افزوده می‌شود."""
        query_vector = None
        if self.vectors is not None:
            try:
                query_vector = embedding_service.embed_query(question, self.embedding_model)
            except embedding_service.EmbeddingError as exc:
                log.warning("Query embedding failed: %s", exc)

        results = hybrid_search(question, self.chunks, self.bm25, self.vectors, query_vector, top_k)
        if is_investment_question(question) and self.pages:
            seen = {(r["source"], r["page_number"], r["text"]) for r in results}
            for q in _AUDIT_QUERIES:
                for extra in hybrid_search(q, [c for c in self.chunks if c.get("kind") == "pdf"],
                                           top_k=1):
                    key = (extra["source"], extra["page_number"], extra["text"])
                    if key not in seen:
                        seen.add(key)
                        results.append(extra)
        return results
