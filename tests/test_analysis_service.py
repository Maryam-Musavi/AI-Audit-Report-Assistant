import pytest

from backend.paths import EXCEL_PATH, PDF_PATH
from backend.services import analysis_service as a
from backend.services.answer_service import unverified_numbers
from backend.services.blocks_service import blocks_from_excel
from backend.services.document_service import is_investment_question
from backend.services.pdf_service import extract_all_pages
from backend.services.retrieval_service import BM25, hybrid_search
from backend.services.table_service import table_chunks


@pytest.fixture(scope="module")
def blocks():
    return blocks_from_excel(EXCEL_PATH)[0]


@pytest.fixture(scope="module")
def indicators(blocks):
    return a.compute_indicators(blocks)


def test_periods(indicators):
    assert indicators["period"] == "1403/12/30"
    assert indicators["previous_period"] == "1402/12/29"


def test_indicator_values(indicators):
    ind = {i["key"]: i for i in indicators["indicators"]}
    assert ind["revenue_growth"]["value"] == pytest.approx((4425065684 - 3346528439) / 3346528439 * 100, abs=1e-3)
    assert ind["net_profit_growth"]["value"] == pytest.approx((209569140 - 282198182) / 282198182 * 100, abs=1e-3)
    assert ind["current_ratio"]["value"] == pytest.approx(831685903 / 434324759, abs=1e-4)
    assert ind["quick_ratio"]["value"] == pytest.approx((831685903 - 269971391 - 9753565) / 434324759, abs=1e-4)
    assert ind["roe"]["value"] == pytest.approx(209569140 / ((644176135 + 636119878) / 2) * 100, abs=1e-3)
    assert ind["interest_coverage"]["value"] == pytest.approx(241065837 / 10613599, abs=1e-3)
    assert ind["free_cash_flow"]["value"] == 265683519 - 39891963 - 77402
    assert ind["net_profit_growth"]["assessment"] == "ضعف"
    assert ind["debt_ratio"]["assessment"] == "قوت"


def test_items_have_sources(indicators):
    revenue = indicators["items"]["revenue"]
    assert revenue["current"] == 4425065684
    assert revenue["previous"] == 3346528439
    assert "ردیف Excel" in revenue["source"]


def test_missing_data_is_skipped_not_guessed():
    assert a.compute_indicators([]) == {"period": None, "previous_period": None, "items": {}, "indicators": []}


def test_audit_opinion_detected_from_sample():
    audit = a.detect_audit_opinion(extract_all_pages(PDF_PATH))
    assert audit["opinion"] == {"type": "مشروط", "page": 2}
    titles = [e["title"] for e in audit["emphasis"]]
    assert any("دعاوی حقوقی" in t for t in titles)


def test_audit_opinion_variants():
    assert a.detect_audit_opinion(["متن", "اظهارنظر مقبول"])["opinion"]["type"].startswith("مقبول")
    assert a.detect_audit_opinion(["عدم اظهار نظر"])["opinion"]["type"] == "عدم اظهارنظر"
    assert a.detect_audit_opinion(["بدون نظر"])["opinion"] is None


def test_facts_text_contains_numbers_and_sources(indicators):
    text = a.facts_text(indicators, {"opinion": {"type": "مشروط", "page": 2}, "emphasis": []})
    assert "4,425,065,684" in text and "ردیف Excel" in text and "مشروط" in text


def test_table_chunks_keep_title_and_rows(blocks):
    chunks = table_chunks(blocks, "Table.xlsx")
    assert all(c["kind"] == "table" and c["rows"] for c in chunks)
    assert all(len(c["text"]) < 4000 for c in chunks)
    investees = [c for c in chunks if "سرمایه‌پذیر" in c["title"]]
    assert investees and "پالایش نفت اصفهان" in investees[0]["text"].replace("ي", "ی")


def test_hybrid_search_lexical_and_semantic():
    chunks = [{"text": "جمع بدهی‌ها 100"}, {"text": "موجودی نقد 50"}, {"text": "متن بی‌ربط"}]
    assert hybrid_search("جمع بدهی‌ها", chunks)[0]["text"].startswith("جمع بدهی")
    assert hybrid_search("واژه‌ای ناموجود", chunks) == []
    vectors = [[1, 0], [0, 1], [0.7, 0.7]]
    result = hybrid_search("پول نقد", chunks, BM25([c["text"] for c in chunks]), vectors, [0, 1], top_k=2)
    assert result[0]["text"] == "موجودی نقد 50"


def test_bm25_ignores_stopwords():
    bm = BM25(["شرکت و سود", "شرکت"])
    assert bm.scores("شرکت") == [0, 0]


def test_unverified_numbers():
    sources = ["سود خالص 209,569,140 در 1403/12/30", "نسبت جاری = 1.91"]
    assert unverified_numbers("سود 209,569,140 و نسبت 1.91 در سال 1403 [شاهد 12]", sources) == []
    assert unverified_numbers("سود 209,569,141", sources) == ["209569141"]


def test_investment_intent():
    assert is_investment_question("آیا در این شرکت سرمایه‌گذاری کنیم؟")
    assert is_investment_question("ریسک‌های شرکت چیست")
    assert not is_investment_question("سود خالص چقدر است")


def test_ensure_mentions_adds_missing_audit_opinion():
    from backend.services.answer_service import ensure_mentions
    from backend.services.document_service import KnowledgeBase

    kb = KnowledgeBase()
    kb.audit = {"opinion": {"type": "مشروط", "page": 2}, "emphasis": [{"title": "ابهام زمین", "page": 3}]}
    required = kb.required_mentions("آیا سرمایه‌گذاری کنیم؟")
    assert "مشروط" in ensure_mentions("سودآوری خوب است.", required)
    assert ensure_mentions("اظهارنظر مشروط است.", required) == "اظهارنظر مشروط است."
    assert kb.required_mentions("سود خالص چقدر است") == []
