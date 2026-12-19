"""Embedding با Ollama و حافظهٔ پنهان روی دیسک (هر متن فقط یک بار محاسبه می‌شود).

اگر Ollama در دسترس نباشد EmbeddingError می‌دهد و سامانه با جست‌وجوی واژه‌ای ادامه می‌دهد.
"""

import hashlib
import json
import math
import threading

import httpx

from backend import config
from backend.paths import GENERATED

CACHE_PATH = GENERATED / "embeddings_cache.json"
# مدل‌های qwen3-embedding برای پرسش، دستورالعمل کوتاه می‌خواهند؛ برای متن اسناد نه.
QUERY_PREFIX = "Instruct: Given a question about a company's financial statements or audit report, retrieve relevant passages\nQuery: "
BATCH = 32

_lock = threading.Lock()
_cache = None


class EmbeddingError(RuntimeError):
    pass


def _key(model, text):
    return hashlib.sha256(f"{model}\n{text}".encode("utf-8")).hexdigest()


def _load_cache():
    global _cache
    if _cache is None:
        try:
            _cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            _cache = {}
    return _cache


def _save_cache():
    tmp = CACHE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(_cache), encoding="utf-8")
    tmp.replace(CACHE_PATH)


def _request(texts, model):
    try:
        response = httpx.post(
            f"{config.OLLAMA_URL}/api/embed",
            json={"model": model, "input": texts, "options": {"num_ctx": 2048}, "truncate": True},
            timeout=config.LLM_TIMEOUT,
        )
        response.raise_for_status()
        vectors = response.json()["embeddings"]
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise EmbeddingError(f"Embedding with {model} failed: {exc}") from exc
    if len(vectors) != len(texts):
        raise EmbeddingError("Embedding count does not match input count.")
    return [_normalize(v) for v in vectors]


def _normalize(vector):
    length = math.sqrt(sum(x * x for x in vector)) or 1.0
    return [x / length for x in vector]


def embed_texts(texts, model=None):
    """بردار نرمال‌شدهٔ هر متن؛ از حافظهٔ پنهان استفاده می‌کند."""
    model = model or config.OLLAMA_EMBED_MODEL
    with _lock:
        cache = _load_cache()
        missing = [t for t in dict.fromkeys(texts) if _key(model, t) not in cache]
        for start in range(0, len(missing), BATCH):
            batch = missing[start:start + BATCH]
            for text, vector in zip(batch, _request(batch, model)):
                cache[_key(model, text)] = [round(x, 6) for x in vector]
        if missing:
            _save_cache()
        return [cache[_key(model, t)] for t in texts]


def embed_query(question, model=None):
    model = model or config.OLLAMA_EMBED_MODEL
    prefix = QUERY_PREFIX if "qwen3-embedding" in model else ""
    return _request([prefix + question], model)[0]


def cosine(a, b):
    return sum(x * y for x, y in zip(a, b))
