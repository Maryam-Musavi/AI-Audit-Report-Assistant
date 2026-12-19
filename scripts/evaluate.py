"""ارزیابی سرتاسری پاسخ‌ها روی گزارش نمونه با مدل واقعی Ollama.

اجرا (از ریشهٔ پروژه، Ollama باید اجرا باشد):
    python -m scripts.evaluate
    python -m scripts.evaluate --model qwen3.5:4b --no-embeddings
    python -m scripts.evaluate --only invest_decision opinion

برای هر سؤال: آیا همهٔ مقادیر مورد انتظار در پاسخ آمده‌اند، آیا سؤال‌های بی‌پاسخ
صریحاً «شواهد کافی نیست» گرفته‌اند، اعداد تأییدنشده و زمان پاسخ. گزارش کامل در
data/generated/eval_report.json ذخیره می‌شود.
"""

import argparse
import json
import re
import time

from backend import config
from backend.paths import EXCEL_PATH, GENERATED, PDF_PATH, ROOT
from backend.services.answer_service import OllamaError, answer_with_check, ensure_mentions, fit_evidence, is_refusal
from backend.services.document_service import KnowledgeBase
from backend.utils.text import normalize_fa

QUESTIONS = ROOT / "data" / "eval" / "questions.json"
REPORT = GENERATED / "eval_report.json"


def _plain(text):
    text = normalize_fa(text).replace("٬", ",").replace("٫", ".")
    text = text.replace("ي", "ی").replace("ك", "ک").replace("‌", " ")
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return re.sub(r"\s+", " ", text)


def _contains(answer, expected):
    answer = _plain(answer)
    expected = _plain(expected)
    if re.fullmatch(r"[\d.]+", expected):
        return re.search(rf"(?<![\d.]){re.escape(expected)}(?![\d]|\.\d)", answer) is not None
    return expected.replace(" ", "") in answer.replace(" ", "")


def evaluate(case, kb, top_k):
    started = time.perf_counter()
    evidence = kb.search(case["question"], top_k=top_k)
    facts = kb.facts()
    evidence = fit_evidence(evidence, facts)
    answer, usage, unverified = answer_with_check(case["question"], evidence, facts)
    answer = ensure_mentions(answer, kb.required_mentions(case["question"]))
    seconds = round(time.perf_counter() - started, 2)
    refused = is_refusal(answer)

    if case.get("unanswerable"):
        passed, missing = refused, []
    else:
        missing = [group for group in case["expect"] if not any(_contains(answer, alt) for alt in group)]
        # پاسخ با عدد تأییدنشده هم مردود است (سخت‌گیرانه)
        passed = not missing and not refused and not unverified
    return {
        "id": case["id"], "question": case["question"], "passed": passed, "missing": missing,
        "refused": refused, "unverified_numbers": unverified, "seconds": seconds,
        "attempts": usage.get("attempts"),
        "prompt_tokens": usage.get("prompt_tokens"), "completion_tokens": usage.get("completion_tokens"),
        "evidence": [f"{e.get('title') or ''} {e['source']} p{e['page_number']}".strip() for e in evidence],
        "answer": answer,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model")
    parser.add_argument("--no-embeddings", action="store_true")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    if args.model:
        config.OLLAMA_MODEL = args.model

    cases = json.loads(QUESTIONS.read_text(encoding="utf-8"))
    if args.only:
        cases = [c for c in cases if c["id"] in args.only]

    kb = KnowledgeBase()
    info = kb.load(PDF_PATH, EXCEL_PATH, use_embeddings=not args.no_embeddings)
    print(f"model={config.OLLAMA_MODEL} semantic={info['semantic_search']} chunks={info['chunk_count']}")

    results = []
    for case in cases:
        try:
            r = evaluate(case, kb, args.top_k)
        except OllamaError as exc:
            r = {"id": case["id"], "question": case["question"], "passed": False, "missing": [],
                 "refused": False, "unverified_numbers": [], "seconds": 0, "attempts": 0,
                 "error": str(exc), "answer": ""}
            print(f"[ERROR] {case['id']}: {exc}", flush=True)
        results.append(r)
        mark = "PASS" if r["passed"] else "FAIL"
        extra = f" missing={r['missing']}" if r["missing"] else ""
        extra += " (refused)" if r["refused"] and not case.get("unanswerable") else ""
        extra += f" unverified={r['unverified_numbers']}" if r["unverified_numbers"] else ""
        extra += f" attempts={r['attempts']}" if r["attempts"] and r["attempts"] > 1 else ""
        print(f"[{mark}] {r['id']:<20} {r['seconds']:>6}s{extra}", flush=True)

    passed = sum(r["passed"] for r in results)
    answerable = [r for r, c in zip(results, cases) if not c.get("unanswerable")]
    unanswerable = [r for r, c in zip(results, cases) if c.get("unanswerable")]
    summary = {
        "model": config.OLLAMA_MODEL,
        "semantic_search": info["semantic_search"],
        "accuracy": round(passed / len(results), 3) if results else None,
        "answerable_accuracy": round(sum(r["passed"] for r in answerable) / len(answerable), 3) if answerable else None,
        "refusal_accuracy": round(sum(r["passed"] for r in unanswerable) / len(unanswerable), 3) if unanswerable else None,
        "answers_with_unverified_numbers": sum(bool(r["unverified_numbers"]) for r in results),
        "avg_seconds": round(sum(r["seconds"] for r in results) / len(results), 2) if results else None,
    }
    REPORT.write_text(json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
                      encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Report: {REPORT}")


if __name__ == "__main__":
    main()
