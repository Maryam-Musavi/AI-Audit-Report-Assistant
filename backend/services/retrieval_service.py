"""بازیابی شواهد: جست‌وجوی واژه‌ای (BM25) + جست‌وجوی معنایی (embedding) با ادغام RRF."""

import math
import re
from collections import Counter

from backend.utils.text import norm

# واژه‌های پرتکرار بی‌اثر در جست‌وجو
STOPWORDS = {
    "و", "در", "به", "از", "که", "این", "آن", "با", "را", "برای", "تا", "یا", "هم", "می", "است",
    "شده", "شود", "بود", "های", "ها", "ای", "اند", "کرد", "کند", "شد", "بر", "هر", "نیز", "اما",
    "چه", "چقدر", "چند", "چیست", "کدام", "آیا", "سال", "شرکت", "مالی", "مبلغ", "میزان", "چطور",
    "چگونه", "بوده", "دارد", "کنیم", "باید", "گزارش", "بگو", "توضیح", "بده", "لطفا", "مورد",
}


def normalize_number(token):
    if re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}|\d{1,3}(?:\.\d{3}){2,}", token):
        return token.replace(",", "").replace(".", "")
    return token


def _tokens(text):
    raw = re.findall(r"\d+(?:[,.]\d+)*|[^\W\d_]+", norm(text))
    return [normalize_number(t) for t in raw]


def _words(text):
    return set(_tokens(text))


def retrieve_chunk(question, chunks, top_k=3):
    """بازیابی ساده بر اساس تعداد واژه‌های مشترک (نسخهٔ اول پروژه)."""
    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    question_words = _words(question)
    if not question_words:
        return []

    results = []
    for chunk in chunks:
        score = len(question_words & _words(chunk["text"]))
        if score > 0:
            results.append({**chunk, "score": score})

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:top_k]


# ---------------------------------------------------------------- BM25

class BM25:
    def __init__(self, texts, k1=1.5, b=0.75):
        self.k1, self.b = k1, b
        self.docs = [Counter(_tokens(t)) for t in texts]
        self.lengths = [sum(d.values()) for d in self.docs]
        self.avg = (sum(self.lengths) / len(self.lengths)) if self.docs else 0
        df = Counter()
        for d in self.docs:
            df.update(d.keys())
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, question):
        terms = [t for t in dict.fromkeys(_tokens(question)) if t not in STOPWORDS]
        out = []
        for doc, length in zip(self.docs, self.lengths):
            s = 0.0
            for t in terms:
                f = doc.get(t)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (
                        f + self.k1 * (1 - self.b + self.b * length / (self.avg or 1)))
            out.append(s)
        return out


# ---------------------------------------------------------------- جست‌وجوی ترکیبی

MIN_SIMILARITY = 0.45  # زیر این شباهت، قطعه به‌عنوان شاهد معنایی پذیرفته نمی‌شود
RRF_K = 60


def hybrid_search(question, chunks, bm25=None, vectors=None, query_vector=None, top_k=5):
    """ترکیب رتبهٔ BM25 و شباهت معنایی. فهرست خالی یعنی هیچ شاهدی پیدا نشد."""
    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")
    if not chunks:
        return []
    bm25 = bm25 or BM25([c["text"] for c in chunks])
    lexical = bm25.scores(question)

    fused = Counter()
    lex_rank = sorted((i for i, s in enumerate(lexical) if s > 0), key=lambda i: -lexical[i])
    for rank, i in enumerate(lex_rank):
        fused[i] += 1 / (RRF_K + rank)

    semantic = [None] * len(chunks)
    if vectors is not None and query_vector is not None:
        semantic = [sum(x * y for x, y in zip(v, query_vector)) for v in vectors]
        sem_rank = sorted((i for i, s in enumerate(semantic) if s >= MIN_SIMILARITY),
                          key=lambda i: -semantic[i])
        for rank, i in enumerate(sem_rank):
            fused[i] += 1 / (RRF_K + rank)

    results = []
    for i, score in fused.most_common(top_k):
        results.append({
            **chunks[i],
            "score": round(score * 1000, 2),
            "lexical_score": round(lexical[i], 3),
            "semantic_score": None if semantic[i] is None else round(semantic[i], 3),
        })
    return results
