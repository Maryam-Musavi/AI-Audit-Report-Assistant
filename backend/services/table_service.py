"""تبدیل جدول‌های Excel کدال به قطعه‌های قابل بازیابی (با حفظ عنوان جدول و ردیف‌های Excel)."""

from pathlib import Path

from backend.services.blocks_service import block_to_text, blocks_from_excel

MAX_TABLE_CHARS = 1800


def _render(block, rows):
    part = {**block, "rows": rows}
    text = block_to_text(part)
    return text.split("\n\nنکات قابل جست‌وجو:")[0].strip()


def table_chunks(blocks, source):
    """هر جدول یک یا چند قطعه؛ جدول‌های بزرگ بر اساس ردیف تقسیم می‌شوند و هدر تکرار می‌شود."""
    chunks = []
    for block in blocks:
        rows = block["rows"]
        if not rows:
            continue
        groups, current = [], []
        for row in rows:
            candidate = current + [row]
            if current and len(_render(block, candidate)) > MAX_TABLE_CHARS:
                groups.append(current)
                current = [row]
            else:
                current = candidate
        groups.append(current)

        for group in groups:
            chunks.append({
                "kind": "table",
                "source": source,
                "page_number": None,
                "title": block["title"].replace("ي", "ی").replace("ك", "ک"),
                "section": block["section"].replace("ي", "ی").replace("ك", "ک"),
                "rows": f"{group[0]['row']}-{group[-1]['row']}",
                "text": _render(block, group),
            })
    return chunks


def load_excel(path, source=None):
    """(blocks, chunks) برای یک فایل Excel کدال."""
    blocks, _, _ = blocks_from_excel(path)
    return blocks, table_chunks(blocks, source or Path(path).name)
