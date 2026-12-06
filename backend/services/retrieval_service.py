import re

from backend.utils.text import norm


def normalize_number(token):
    if re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}|\d{1,3}(?:\.\d{3}){2,}", token):
        return token.replace(",", "").replace(".", "")
    return token

def _words(text):
    tokens = (re.findall(r"\d+(?:[,.]\d+)*|[^\W\d_]+", norm(text)))

    normalized_tokens = set()

    for token in tokens:
        normalized_token = normalize_number(token)
        normalized_tokens.add(normalized_token)

    return normalized_tokens

def retrieve_chunk(question, chunks, top_k=3):
    if top_k <= 0:
        raise ValueError("top_k must be greater then zero.")
    
    question_words = _words(question)
    if not question_words:
        return []
    
    results = []

    for chunk in chunks:
        chunk_words = _words(chunk["text"])
        score = len(question_words & chunk_words)

        if score > 0:
            results.append({**chunk, "score": score})

    results.sort(key=lambda item: item["score"], reverse=True)
    return results[:top_k]

def test_decimal_is_not_treated_as_grouped_number():
    chunks = [
        {
            "source": "report.pdf",
            "page_number": 1,
            "text": "مقدار 1234",

        },
    ]

    results = retrieve_chunk("1.234", chunks)

    assert results == []




