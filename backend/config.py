"""تنظیمات قابل تغییر با متغیر محیطی یا فایل ‎.env‎ (کلید یا آدرس را در کد ننویسید).

انتخاب پیش‌فرض مدل بر اساس لپ‌تاپ: RTX 3060 با ۶ گیگابایت VRAM و ۱۶ گیگابایت RAM.
  - qwen2.5:7b  دقیق‌ترین پاسخ فارسی در آزمون‌ها (~۳۰ توکن بر ثانیه، ۸۰٪ روی GPU)
  - qwen3.5:4b  جایگزین سریع‌تر (~۷۰ توکن بر ثانیه، کاملاً روی GPU)
  - qwen3-embedding:0.6b  embedding چندزبانه و سبک
"""

import os
from pathlib import Path

try:  # python-dotenv اختیاری است
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # pragma: no cover
    pass


def _bool(name, default):
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:7b")
OLLAMA_EMBED_MODEL = os.getenv("OLLAMA_EMBED_MODEL", "qwen3-embedding:0.6b")
LLM_NUM_CTX = int(os.getenv("LLM_NUM_CTX", "12288"))
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "120"))
USE_EMBEDDINGS = _bool("USE_EMBEDDINGS", True)
PRELOAD_SAMPLE = _bool("PRELOAD_SAMPLE", False)
