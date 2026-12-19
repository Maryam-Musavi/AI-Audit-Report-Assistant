"""شاخص‌های مالی برای تصمیم سرمایه‌گذاری (همه با کد محاسبه می‌شوند، نه با مدل زبانی).

ورودی‌ها از جدول‌های Excel کدال (blocks) و متن PDF گزارش حسابرس می‌آیند. هر شاخص:
مقدار، فرمول، ورودی‌ها با ردیف Excel و یک ارزیابی بر اساس معیارهای عمومی دارد.
معیارها عمومی‌اند و به صنعت، تورم و شرایط بازار بستگی دارند؛ جایگزین تحلیل حرفه‌ای نیستند.
"""

import re

from backend.services import finance_service as fs
from backend.utils.text import norm

BS = "صورت وضعیت مالی"
IS = "صورت سود و زیان"
CF = "صورت جریان‌های نقدی"

# برچسب‌ها (بعد از یکسان‌سازی، برابری دقیق). چند گزینه = اولین مورد موجود.
ITEMS = {
    "revenue": (["درآمدهای عملیاتی"], IS),
    "gross_profit": (["سود(زیان) ناخالص"], IS),
    "operating_profit": (["سود(زیان) عملیاتی"], IS),
    "finance_cost": (["هزینه‌های مالی"], IS),
    "net_profit": (["سود(زیان) خالص"], IS),
    "eps": (["سود (زیان) خالص هر سهم – ریال", "سود(زیان) پایه هر سهم"], IS),
    "total_assets": (["جمع دارایی‌ها"], BS),
    "current_assets": (["جمع دارایی‌های جاری"], BS),
    "inventory": (["موجودی مواد و کالا"], BS),
    "prepayments": (["سفارشات و پیش‌پرداخت‌ها"], BS),
    "cash": (["موجودی نقد"], BS),
    "short_investments": (["سرمایه‌گذاری‌های کوتاه‌مدت"], BS),
    "receivables": (["دریافتنی‌های تجاری و سایر دریافتنی‌ها"], BS),
    "total_liabilities": (["جمع بدهی‌ها"], BS),
    "current_liabilities": (["جمع بدهی‌های جاری"], BS),
    "equity": (["جمع حقوق مالکانه"], BS),
    "short_loans": (["تسهیلات مالی"], BS),
    "long_loans": (["تسهیلات مالی بلندمدت"], BS),
    "operating_cash_flow": (["جریان خالص ورود (خروج) نقد حاصل از فعالیت‌های عملیاتی"], CF),
    "capex": (["پرداخت‌های نقدی برای خرید دارایی‌های ثابت مشهود"], CF),
    "capex_intangible": (["پرداخت‌های نقدی برای خرید دارایی‌های نامشهود"], CF),
    "dividends_paid": (["پرداخت‌های نقدی بابت سود سهام"], CF),
}

ITEM_NAMES = {
    "revenue": "درآمدهای عملیاتی",
    "net_profit": "سود خالص",
    "operating_profit": "سود عملیاتی",
    "gross_profit": "سود ناخالص",
    "eps": "سود هر سهم (ریال)",
    "total_assets": "جمع دارایی‌ها",
    "total_liabilities": "جمع بدهی‌ها",
    "equity": "جمع حقوق مالکانه",
    "cash": "موجودی نقد",
    "operating_cash_flow": "جریان نقد عملیاتی",
    "dividends_paid": "سود سهام نقدی پرداخت‌شده",
}

_DATE = re.compile(r"\d{4}/\d{2}/\d{2}")


def detect_periods(blocks):
    """(دورهٔ جاری، دورهٔ قبل) از سرستون‌های صورت سود و زیان."""
    for b in blocks:
        if fs._key(b["section"]) == fs._key(IS) and fs._key(b["title"]) == fs._key(IS):
            dates = sorted({d for h in b["header"] if "برآورد" not in norm(h)
                            for d in _DATE.findall(norm(h))}, reverse=True)
            if dates:
                return dates[0], (dates[1] if len(dates) > 1 else None)
    return None, None


def _get(blocks, key, period):
    labels, section = ITEMS[key]
    for label in labels:
        try:
            return fs.get_value(label, section, period=period, blocks=blocks)
        except (LookupError, ValueError):
            continue
    return None


def _fmt(value, percent=False, digits=2):
    text = f"{value:,.{digits}f}"
    return text + "٪" if percent else text


def _src(*values):
    rows = sorted({v["excel_row"] for v in values if v})
    return "ردیف Excel " + "، ".join(map(str, rows))


def _grade(value, good, bad, higher_is_better=True):
    if value is None:
        return None
    if higher_is_better:
        return "قوت" if value >= good else ("ضعف" if value < bad else "خنثی")
    return "قوت" if value <= good else ("ضعف" if value > bad else "خنثی")


def _avg(a, b):
    if a and b:
        return (a["value"] + b["value"]) / 2
    return a["value"] if a else None


def compute_indicators(blocks):
    """فهرست شاخص‌ها؛ شاخصی که داده‌اش نیست حذف می‌شود (هرگز حدس زده نمی‌شود)."""
    cur, prev = detect_periods(blocks)
    if cur is None:
        return {"period": None, "previous_period": None, "items": {}, "indicators": []}

    now = {k: _get(blocks, k, cur) for k in ITEMS}
    before = {k: _get(blocks, k, prev) for k in ITEMS} if prev else {k: None for k in ITEMS}
    out = []

    def add(key, name, value, formula, inputs, grade=None, percent=False, note="", digits=2):
        if value is None:
            return
        out.append({
            "key": key, "name": name, "value": round(value, 4),
            "display": _fmt(value, percent, digits), "formula": formula,
            "source": _src(*inputs), "assessment": grade, "note": note,
        })

    def v(d, k):
        return d[k]["value"] if d.get(k) else None

    def ratio(a, b):
        return None if a is None or not b else a / b

    def growth(k):
        a, b = v(now, k), v(before, k)
        return None if a is None or not b else (a - b) / abs(b) * 100

    rev_g = growth("revenue")
    add("revenue_growth", "رشد درآمد عملیاتی", rev_g, "(درآمد جاری − درآمد قبل) ÷ |درآمد قبل|",
        [now["revenue"], before["revenue"]], _grade(rev_g, 15, 0), True)
    np_g = growth("net_profit")
    add("net_profit_growth", "رشد سود خالص", np_g, "(سود خالص جاری − قبل) ÷ |قبل|",
        [now["net_profit"], before["net_profit"]], _grade(np_g, 10, 0), True)

    rev = v(now, "revenue")
    for key, item, name, good, bad in (
        ("gross_margin", "gross_profit", "حاشیه سود ناخالص", 20, 5),
        ("operating_margin", "operating_profit", "حاشیه سود عملیاتی", 15, 3),
        ("net_margin", "net_profit", "حاشیه سود خالص", 10, 3),
    ):
        r = ratio(v(now, item), rev)
        add(key, name, None if r is None else r * 100, f"{ITEM_NAMES.get(item, item)} ÷ درآمد عملیاتی",
            [now[item], now["revenue"]], _grade(None if r is None else r * 100, good, bad), True,
            "معیار حاشیه سود به صنعت وابسته است (مثلاً پالایشگاه‌ها ذاتاً حاشیهٔ کمی دارند).")

    roa = ratio(v(now, "net_profit"), _avg(now["total_assets"], before["total_assets"]))
    add("roa", "بازده دارایی‌ها (ROA)", None if roa is None else roa * 100,
        "سود خالص ÷ میانگین جمع دارایی‌های ابتدا و انتهای دوره",
        [now["net_profit"], now["total_assets"], before["total_assets"]],
        _grade(None if roa is None else roa * 100, 15, 5), True)
    roe = ratio(v(now, "net_profit"), _avg(now["equity"], before["equity"]))
    add("roe", "بازده حقوق مالکانه (ROE)", None if roe is None else roe * 100,
        "سود خالص ÷ میانگین حقوق مالکانهٔ ابتدا و انتهای دوره",
        [now["net_profit"], now["equity"], before["equity"]],
        _grade(None if roe is None else roe * 100, 25, 10), True,
        "در اقتصاد تورمی، ROE را با نرخ تورم و سود سپرده مقایسه کنید.")

    cl = v(now, "current_liabilities")
    cr = ratio(v(now, "current_assets"), cl)
    add("current_ratio", "نسبت جاری", cr, "دارایی‌های جاری ÷ بدهی‌های جاری",
        [now["current_assets"], now["current_liabilities"]], _grade(cr, 1.5, 1))
    if v(now, "current_assets") is not None and cl:
        quick_num = v(now, "current_assets") - (v(now, "inventory") or 0) - (v(now, "prepayments") or 0)
        qr = quick_num / cl
        add("quick_ratio", "نسبت آنی", qr,
            "(دارایی‌های جاری − موجودی مواد و کالا − سفارشات و پیش‌پرداخت‌ها) ÷ بدهی‌های جاری",
            [now["current_assets"], now["inventory"], now["prepayments"], now["current_liabilities"]],
            _grade(qr, 1, 0.5))
    if v(now, "cash") is not None and cl:
        cash_r = (v(now, "cash") + (v(now, "short_investments") or 0)) / cl
        add("cash_ratio", "نسبت نقدی", cash_r, "(موجودی نقد + سرمایه‌گذاری‌های کوتاه‌مدت) ÷ بدهی‌های جاری",
            [now["cash"], now["short_investments"], now["current_liabilities"]], _grade(cash_r, 0.5, 0.1))

    dr = ratio(v(now, "total_liabilities"), v(now, "total_assets"))
    add("debt_ratio", "نسبت بدهی", dr, "جمع بدهی‌ها ÷ جمع دارایی‌ها",
        [now["total_liabilities"], now["total_assets"]], _grade(dr, 0.5, 0.7, higher_is_better=False))
    de = ratio(v(now, "total_liabilities"), v(now, "equity"))
    add("debt_to_equity", "نسبت بدهی به حقوق مالکانه", de, "جمع بدهی‌ها ÷ جمع حقوق مالکانه",
        [now["total_liabilities"], now["equity"]], _grade(de, 1, 2, higher_is_better=False))

    fc = v(now, "finance_cost")
    if fc:
        ic = v(now, "operating_profit") / abs(fc) if v(now, "operating_profit") is not None else None
        add("interest_coverage", "پوشش هزینهٔ مالی", ic, "سود عملیاتی ÷ |هزینه‌های مالی|",
            [now["operating_profit"], now["finance_cost"]], _grade(ic, 3, 1.5))

    ocf, net = v(now, "operating_cash_flow"), v(now, "net_profit")
    if ocf is not None and net:
        q = ocf / net
        add("cash_quality", "کیفیت سود (جریان نقد عملیاتی ÷ سود خالص)", q,
            "جریان خالص نقد عملیاتی ÷ سود خالص", [now["operating_cash_flow"], now["net_profit"]],
            "ضعف" if ocf < 0 else _grade(q, 1, 0.5))
    if ocf is not None and now["capex"]:
        fcf = ocf + v(now, "capex") + (v(now, "capex_intangible") or 0)
        add("free_cash_flow", "جریان نقد آزاد (میلیون ریال)", fcf,
            "جریان نقد عملیاتی + پرداخت برای خرید دارایی‌های ثابت مشهود و نامشهود (منفی)",
            [now["operating_cash_flow"], now["capex"], now["capex_intangible"]],
            "قوت" if fcf > 0 else "ضعف", digits=0)

    rec = v(now, "receivables")
    if rec is not None and rev:
        dso = rec / rev * 365
        add("receivable_days", "دورهٔ وصول مطالبات (روز، تقریبی)", dso,
            "دریافتنی‌های تجاری ÷ درآمد عملیاتی × ۳۶۵", [now["receivables"], now["revenue"]],
            _grade(dso, 60, 120, higher_is_better=False), digits=0,
            note="فروش اعتباری جداگانه در گزارش نیست؛ شاخص تقریبی است.")

    items = {}
    for key, name in ITEM_NAMES.items():
        if now.get(key):
            items[key] = {
                "name": name,
                "current": now[key]["value"],
                "previous": before[key]["value"] if before.get(key) else None,
                "unit": "ریال" if key == "eps" else (now[key]["unit"] or ""),
                "source": _src(now[key], before.get(key)),
            }
    return {"period": cur, "previous_period": prev, "items": items, "indicators": out}


# ---------------------------------------------------------------- نظر حسابرس از متن PDF

_OPINIONS = (
    ("عدم اظهارنظر", ("عدم اظهارنظر", "عدم اظهار نظر")),
    ("مردود", ("اظهارنظر مردود", "اظهار نظر مردود")),
    ("مشروط", ("اظهارنظر مشروط", "اظهار نظر مشروط")),
    ("مقبول (بدون تعدیل)", ("اظهارنظر مقبول", "اظهار نظر مقبول", "اظهارنظر مطلوب")),
)
_HEADING_NUM = re.compile(r"[-\s\d.]+$")


def detect_audit_opinion(pages):
    """نوع اظهارنظر حسابرس و عنوان بندهای ابهام/تأکید با شمارهٔ صفحه (بر اساس متن)."""
    opinion = None
    for label, patterns in _OPINIONS:
        for number, text in enumerate(pages, start=1):
            if any(p in text for p in patterns):
                opinion = {"type": label, "page": number}
                break
        if opinion:
            break

    auditor = None
    for number, text in enumerate(pages, start=1):
        m = re.search(r"(?:موسسه|مؤسسه) حسابرسی\s+([^\n:\[\]]{3,60})", text)
        if m:
            auditor = {"name": "موسسه حسابرسی " + m.group(1).strip(" .،"), "page": number}
            break

    emphasis = []
    going_concern = None
    for number, text in enumerate(pages, start=1):
        for line in text.splitlines():
            line = line.strip()
            if line.startswith("ابهام") and len(line) < 140:
                title = _HEADING_NUM.sub("", line).strip()
                if title and all(e["title"] != title for e in emphasis):
                    emphasis.append({"title": title, "page": number})
        if going_concern is None and re.search(r"ابهام[^.]{0,40}بااهمیت[^.]{0,80}تداوم فعالیت", text):
            going_concern = number
    return {"opinion": opinion, "auditor": auditor, "emphasis": emphasis, "going_concern_page": going_concern}


# ---------------------------------------------------------------- متن برای مدل

_GRADE_FA = {"قوت": "نقطه قوت", "ضعف": "نقطه ضعف", "خنثی": "متوسط"}


GROUPS = (
    ("سودآوری و رشد", ("revenue_growth", "net_profit_growth", "gross_margin", "operating_margin",
                       "net_margin", "roa", "roe")),
    ("نقدینگی (توان پرداخت بدهی‌های کوتاه‌مدت)", ("current_ratio", "quick_ratio", "cash_ratio",
                                                 "receivable_days")),
    ("اهرم مالی و توان بازپرداخت بدهی", ("debt_ratio", "debt_to_equity", "interest_coverage")),
    ("جریان نقد", ("cash_quality", "free_cash_flow")),
)


def _audit_lines(audit):
    lines = []
    if audit.get("auditor"):
        lines.append(f"- حسابرس مستقل و بازرس قانونی: {audit['auditor']['name']} (صفحه {audit['auditor']['page']} PDF)")
    op = audit.get("opinion")
    if op:
        lines.append(f"- نوع اظهارنظر حسابرس: {op['type']} (صفحه {op['page']} PDF؛ تشخیص خودکار از متن)")
    for e in audit.get("emphasis", []):
        lines.append(f"- بند ابهام در گزارش حسابرس: {e['title']} (صفحه {e['page']} PDF)")
    if audit.get("going_concern_page"):
        lines.append(f"- ابهام بااهمیت در تداوم فعالیت (صفحه {audit['going_concern_page']} PDF)")
    return lines


def facts_text(analysis, audit=None, source="Table.xlsx"):
    """خلاصهٔ فشرده و گروه‌بندی‌شدهٔ شاخص‌ها برای قراردادن در پرامپت."""
    lines = []
    if analysis and analysis.get("period"):
        lines.append(f"دورهٔ جاری: {analysis['period']}؛ دورهٔ مقایسه: {analysis['previous_period']}. "
                     f"مبالغ به میلیون ریال (مگر خلاف آن ذکر شود). منبع ارقام: {source}.")
        lines.append("#### اقلام اصلی صورت‌های مالی")
        for item in analysis["items"].values():
            prev = f"؛ دورهٔ قبل: {item['previous']:,}" if item["previous"] is not None else ""
            lines.append(f"- {item['name']}: {item['current']:,}{prev} ({item['source']})")
        by_key = {i["key"]: i for i in analysis["indicators"]}
        for title, keys in GROUPS:
            group = [by_key[k] for k in keys if k in by_key]
            if not group:
                continue
            lines.append(f"#### {title}")
            for ind in group:
                grade = f" — ارزیابی: {_GRADE_FA[ind['assessment']]}" if ind["assessment"] else ""
                lines.append(f"- {ind['name']} = {ind['display']}{grade} (فرمول: {ind['formula']}؛ {ind['source']})")
    if audit and (audit.get("opinion") or audit.get("emphasis") or audit.get("auditor")):
        lines.append("#### نظر حسابرس و ریسک‌های گزارش حسابرسی")
        lines += _audit_lines(audit)
    s = summary(analysis, audit)
    if s["strengths"] or s["weaknesses"]:
        lines.append("#### جمع‌بندی خودکار با معیارهای عمومی (وابسته به صنعت و تورم)")
        lines.append("- نقاط قوت: " + ("؛ ".join(s["strengths"]) or "—"))
        lines.append("- نقاط ضعف و ریسک‌ها: " + ("؛ ".join(s["weaknesses"]) or "—"))
    return "\n".join(lines)


def summary(analysis, audit=None):
    """نقاط قوت و ضعف/ریسک برای نمایش در رابط کاربری."""
    strengths, weaknesses = [], []
    for ind in (analysis or {}).get("indicators", []):
        text = f"{ind['name']}: {ind['display']}"
        if ind["assessment"] == "قوت":
            strengths.append(text)
        elif ind["assessment"] == "ضعف":
            weaknesses.append(text)
    if audit and audit.get("opinion"):
        kind = audit["opinion"]["type"]
        text = f"اظهارنظر حسابرس: {kind}"
        (strengths if kind.startswith("مقبول") else weaknesses).append(text)
    for e in (audit or {}).get("emphasis", []):
        weaknesses.append(f"{e['title']} (بند ابهام حسابرس)")
    if audit and audit.get("going_concern_page"):
        weaknesses.append("ابهام بااهمیت در تداوم فعالیت")
    return {"strengths": strengths, "weaknesses": weaknesses}
