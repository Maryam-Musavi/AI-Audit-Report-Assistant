def chunk_pages(page_records, chunk_size=1000, overlap=0):
    """متن هر صفحه را به قطعه‌های حداکثر chunk_size نویسه تقسیم می‌کند.

    overlap: چند نویسه از انتهای هر قطعه در ابتدای قطعهٔ بعدی تکرار شود تا
    جمله‌ای که روی مرز دو قطعه افتاده از دست نرود.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")
    if overlap < 0 or overlap >= chunk_size:
        raise ValueError("overlap must be between 0 and chunk_size - 1.")

    step = chunk_size - overlap
    chunks = []

    for page in page_records:
        text = page["text"]

        for start in range(0, len(text), step):
            chunk_text = text[start:start + chunk_size]

            if chunk_text.strip():
                chunks.append({
                    "source": page["source"],
                    "page_number": page["page_number"],
                    "text": chunk_text,
                })
            if start + chunk_size >= len(text):
                break

    return chunks
