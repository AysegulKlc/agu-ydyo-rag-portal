"""Deterministik Türkiye resmî tatil ve iş günü hesaplayıcısı (2026–2027).

Dayanak belgeler:
- ACTIVE · Kanun 2429 Ulusal Bayram ve Genel Tatiller (Madde 1–2)
- ACTIVE · Resmi Tatiller Listesi 2026 (Tatil Rehberi, p.1)
- ACTIVE · Resmi Tatiller Listesi 2027 (Tatil Rehberi, p.1 — OCR)
- ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 (Madde 11, 13)
"""

from dataclasses import dataclass
from datetime import date, timedelta
import re


@dataclass(frozen=True)
class ProcedureRule:
    key: str
    label: str
    business_days: int
    start_hint: str
    citation: str
    summary: str


PROCEDURES: list[ProcedureRule] = [
    ProcedureRule(
        key="grade_appeal",
        label="Exam Grade Appeal (2 business days)",
        business_days=2,
        start_hint="Date exam grades are officially announced",
        citation="ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 13 · p.4",
        summary="Written appeal to the School Directorate within 2 business days after grade announcement.",
    ),
    ProcedureRule(
        key="medical_report",
        label="Medical Report Submission (5 business days)",
        business_days=5,
        start_hint="End date of the medical report period",
        citation="ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 11(1) · p.3",
        summary="Submit valid medical report to YDYO within 5 business days after the report period ends.",
    ),
    ProcedureRule(
        key="other_excuse",
        label="Other Excuse Documentation (5 business days)",
        business_days=5,
        start_hint="Date the excuse occurred (bereavement, university event, club activity)",
        citation="ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 11(2) · p.4",
        summary="Documented non-medical excuses must be submitted within 5 business days of occurrence.",
    ),
    ProcedureRule(
        key="appeal_review",
        label="Appeal Commission Review (10 business days)",
        business_days=10,
        start_hint="Date the written grade appeal is submitted",
        citation="ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 13 · p.4",
        summary="Commission evaluation and notification are finalized within 10 business days of submission.",
    ),
]

_LAW_2429 = "ACTIVE · Kanun 2429 Ulusal Bayram ve Genel Tatiller · Madde 1–2 · p.2"
_LAW_2429_M2 = "ACTIVE · Kanun 2429 Ulusal Bayram ve Genel Tatiller · Madde 2 · p.2"
_LIST_2026 = "ACTIVE · Resmi Tatiller Listesi 2026 (Tatil Rehberi) · p.1"
_LIST_2027 = "ACTIVE · Resmi Tatiller Listesi 2027 (Tatil Rehberi) · p.1"
_CAL_2026_2027 = "ACTIVE · AGÜ Akademik Takvim 2026-2027 · p.1"

# Akademik takvimdeki ara tatiller (Kanun 2429 resmî tatili değildir; idari ofis çalışma durumu için HITL uyarısı üretilir)
ACADEMIC_BREAK_DATES: dict[date, tuple[str, str]] = {
    date(2027, 3, 8): ("Spring Semester Mid-Term Break (Bahar Yarıyılı Ara Tatili)", _CAL_2026_2027),
    date(2027, 3, 12): ("Spring Semester Mid-Term Break (Bahar Yarıyılı Ara Tatili)", _CAL_2026_2027),
    date(2027, 5, 20): ("Spring Semester Mid-Term Break (Bahar Yarıyılı Ara Tatili)", _CAL_2026_2027),
    date(2027, 5, 21): ("Spring Semester Mid-Term Break (Bahar Yarıyılı Ara Tatili)", _CAL_2026_2027),
}

# Tam gün resmî tatiller (iş günü sayılmaz)
FULL_DAY_HOLIDAYS: dict[date, tuple[str, str]] = {
    # --- 2026 ---
    date(2026, 1, 1): ("New Year's Day (Yılbaşı)", _LIST_2026),
    date(2026, 3, 20): ("Ramazan Bayramı — Day 1", _LIST_2026),
    date(2026, 3, 21): ("Ramazan Bayramı — Day 2", _LIST_2026),
    date(2026, 3, 22): ("Ramazan Bayramı — Day 3", _LIST_2026),
    date(2026, 4, 23): ("National Sovereignty and Children's Day (23 Nisan)", _LIST_2026),
    date(2026, 5, 1): ("Labor and Solidarity Day (1 Mayıs)", _LIST_2026),
    date(2026, 5, 19): ("Commemoration of Atatürk, Youth and Sports Day (19 Mayıs)", _LIST_2026),
    date(2026, 5, 27): ("Kurban Bayramı — Day 1", _LIST_2026),
    date(2026, 5, 28): ("Kurban Bayramı — Day 2", _LIST_2026),
    date(2026, 5, 29): ("Kurban Bayramı — Day 3", _LIST_2026),
    date(2026, 5, 30): ("Kurban Bayramı — Day 4", _LIST_2026),
    date(2026, 7, 15): ("Democracy and National Unity Day (15 Temmuz)", _LIST_2026),
    date(2026, 8, 30): ("Victory Day (30 Ağustos)", _LIST_2026),
    date(2026, 10, 29): ("Republic Day (29 Ekim)", _LAW_2429),
    # --- 2027 ---
    date(2027, 1, 1): ("New Year's Day (Yılbaşı)", _LIST_2027),
    date(2027, 3, 9): ("Ramazan Bayramı — Day 1", _LIST_2027),
    date(2027, 3, 10): ("Ramazan Bayramı — Day 2", _LIST_2027),
    date(2027, 3, 11): ("Ramazan Bayramı — Day 3", _LIST_2027),
    date(2027, 4, 23): ("National Sovereignty and Children's Day (23 Nisan)", _LIST_2027),
    date(2027, 5, 1): ("Labor and Solidarity Day (1 Mayıs)", _LIST_2027),
    date(2027, 5, 16): ("Kurban Bayramı — Day 1", _LIST_2027),
    date(2027, 5, 17): ("Kurban Bayramı — Day 2", _LIST_2027),
    date(2027, 5, 18): ("Kurban Bayramı — Day 3", _LIST_2027),
    date(2027, 5, 19): (
        "Kurban Bayramı — Day 4 & Commemoration of Atatürk, Youth and Sports Day (19 Mayıs)",
        _LIST_2027,
    ),
    date(2027, 7, 15): ("Democracy and National Unity Day (15 Temmuz)", _LIST_2027),
    date(2027, 8, 30): ("Victory Day (30 Ağustos)", _LIST_2027),
    date(2027, 10, 29): ("Republic Day (29 Ekim)", _LAW_2429),
}

# Yarım gün arife / öğleden sonra tatiller (Kanun 2429 uyarınca 13:00'ten itibaren)
HALF_DAY_HOLIDAYS: dict[date, tuple[str, str]] = {
    date(2026, 3, 19): ("Ramazan Bayramı Eve — Half Day from 13:00 (Arife)", _LIST_2026),
    date(2026, 5, 26): ("Kurban Bayramı Eve — Half Day from 13:00 (Arife)", _LIST_2026),
    date(2026, 10, 28): ("Republic Day Eve — Half Day from 13:00 (Arife)", _LAW_2429),
    date(2027, 3, 8): ("Ramazan Bayramı Eve — Half Day from 13:00 (Arife)", _LAW_2429),
    date(2027, 5, 15): ("Kurban Bayramı Eve — Saturday (Arife)", _LAW_2429),
    date(2027, 10, 28): ("Republic Day Eve — Half Day from 13:00 (Arife)", _LAW_2429),
}


def check_date_status(day: date) -> dict:
    """Belirli bir günün resmî tatil / hafta sonu / iş günü durumunu döner."""
    if day in FULL_DAY_HOLIDAYS:
        name, citation = FULL_DAY_HOLIDAYS[day]
        return {
            "date": day,
            "is_business_day": False,
            "kind": "Official Public Holiday",
            "detail": name,
            "citation": citation,
        }
    if day.weekday() >= 5:
        return {
            "date": day,
            "is_business_day": False,
            "kind": "Weekend",
            "detail": day.strftime("%A"),
            "citation": _LAW_2429,
        }
    if day in HALF_DAY_HOLIDAYS:
        name, citation = HALF_DAY_HOLIDAYS[day]
        return {
            "date": day,
            "is_business_day": True,
            "kind": "Half-Day Holiday (Eve)",
            "detail": f"{name} — verify office closing time (13:00)",
            "citation": citation,
        }
    extra = ""
    if day == date(2026, 4, 24):
        extra = " (Note: 23 April 2026 is an official holiday; 24 April is only a suggested bridge day with leave, not an official public holiday.)"
    return {
        "date": day,
        "is_business_day": True,
        "kind": "Business Day",
        "detail": f"Regular working {day.strftime('%A')}{extra}",
        "citation": _LIST_2026 if day.year == 2026 else (_LIST_2027 if day.year == 2027 else _LAW_2429),
    }


def add_business_days(start: date, business_days: int, skip_half_days: bool = False) -> dict:
    """Başlangıç tarihinden sonraki N iş gününü hafta sonu ve 2026–2027 resmî
    tatillerini atlayarak deterministik olarak hesaplar."""
    if business_days < 0:
        raise ValueError("business_days must be >= 0")

    current = start
    counted = 0
    trace: list[dict] = []
    skipped: list[dict] = []
    half_days: list[dict] = []

    while counted < business_days:
        current += timedelta(days=1)
        status = check_date_status(current)
        is_half = status["kind"] == "Half-Day Holiday (Eve)"
        if not status["is_business_day"] or (skip_half_days and is_half):
            entry = {
                "date": current,
                "day_name": current.strftime("%A"),
                "action": "Skipped",
                "reason": f"{status['kind']}: {status['detail']}",
                "citation": status["citation"],
            }
            skipped.append(entry)
            trace.append(entry)
        else:
            counted += 1
            note = f"Business Day {counted}"
            if is_half:
                note += f" ({status['detail']})"
                half_days.append({"date": current, "detail": status["detail"], "citation": status["citation"]})
            trace.append({
                "date": current,
                "day_name": current.strftime("%A"),
                "action": f"Counted ({counted}/{business_days})",
                "reason": note,
                "citation": status["citation"],
            })

    return {
        "start_date": start,
        "business_days": business_days,
        "deadline": current,
        "skipped": skipped,
        "half_days": half_days,
        "trace": trace,
    }


# --- Deterministik tatil & tarih QA motoru (2026–2027 + Kanun 2429) ---

HOLIDAY_SUMMARIES: dict[int, list[tuple[str, str, str]]] = {
    2026: [
        ("New Year's Day (Yılbaşı)", "1 January 2026 (Thursday, 1 day)", _LIST_2026),
        ("Ramazan Bayramı", "20–22 March 2026 (Friday–Sunday, 3.5 days including half-day Arife on 19 March afternoon)", _LIST_2026),
        ("National Sovereignty and Children's Day (23 Nisan)", "23 April 2026 (Thursday, 1 day)", _LIST_2026),
        ("Labor and Solidarity Day (1 Mayıs)", "1 May 2026 (Friday, 1 day)", _LIST_2026),
        ("Commemoration of Atatürk, Youth and Sports Day (19 Mayıs)", "19 May 2026 (Tuesday, 1 day)", _LIST_2026),
        ("Kurban Bayramı", "27–30 May 2026 (Wednesday–Saturday, 4.5 days including half-day Arife on 26 May afternoon)", _LIST_2026),
        ("Democracy and National Unity Day (15 Temmuz)", "15 July 2026 (Wednesday, 1 day)", _LIST_2026),
        ("Victory Day (30 Ağustos)", "30 August 2026 (Sunday, 1 day)", _LIST_2026),
        ("Republic Day (29 Ekim)", "29 October 2026 (Thursday, 1.5 days; begins at 13:00 on 28 October per Law No. 2429 Art. 1)", _LAW_2429),
    ],
    2027: [
        ("New Year's Day (Yılbaşı)", "1 January 2027 (Friday, 1 day)", _LIST_2027),
        ("Ramazan Bayramı", "9–11 March 2027 (Tuesday–Thursday, 3 days; half-day Arife on 8 March afternoon)", _LIST_2027),
        ("National Sovereignty and Children's Day (23 Nisan)", "23 April 2027 (Friday, 1 day)", _LIST_2027),
        ("Labor and Solidarity Day (1 Mayıs)", "1 May 2027 (Saturday, 1 day)", _LIST_2027),
        ("Kurban Bayramı", "16–19 May 2027 (Sunday–Wednesday, 4 days; Arife on Saturday, 15 May)", _LIST_2027),
        ("Commemoration of Atatürk, Youth and Sports Day (19 Mayıs)", "19 May 2027 (Wednesday, 1 day — coincides with Kurban Bayramı Day 4)", _LIST_2027),
        ("Democracy and National Unity Day (15 Temmuz)", "15 July 2027 (Thursday, 1 day)", _LIST_2027),
        ("Victory Day (30 Ağustos)", "30 August 2027 (Monday, 1 day)", _LIST_2027),
        ("Republic Day (29 Ekim)", "29 October 2027 (Friday, 1 day; begins at 13:00 on 28 October per Law No. 2429 Art. 1)", _LAW_2429),
    ],
}

_MONTH_MAP: dict[str, int] = {
    "january": 1, "ocak": 1,
    "february": 2, "şubat": 2, "subat": 2,
    "march": 3, "mart": 3,
    "april": 4, "nisan": 4,
    "may": 5, "mayıs": 5, "mayis": 5,
    "june": 6, "haziran": 6,
    "july": 7, "temmuz": 7,
    "august": 8, "ağustos": 8, "agustos": 8,
    "september": 9, "eylül": 9, "eylul": 9,
    "october": 10, "ekim": 10,
    "november": 11, "kasım": 11, "kasim": 11,
    "december": 12, "aralık": 12, "aralik": 12,
}
_MONTH_PAT = "|".join(_MONTH_MAP.keys())
_DMY_RE = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH_PAT})\s+(202[67])\b", re.I)
_MDY_RE = re.compile(rf"\b({_MONTH_PAT})\s+(\d{{1,2}}),?\s+(202[67])\b", re.I)
_YEAR_2627_RE = re.compile(r"(?<!\d)(2026|2027)(?!\d)")

_NAMED_HOLIDAY_KEYS: list[tuple[tuple[str, ...], int]] = [
    (("new year", "yılbaşı", "yilbasi"), 0),
    (("ramazan", "ramadan"), 1),
    (("23 april", "april 23", "23 nisan", "sovereignty", "children"), 2),
    (("1 may", "may 1", "1 mayıs", "labor day", "labour day", "emek"), 3),
    (("19 may", "may 19", "19 mayıs", "youth and sports", "atatürk"), 4),  # 2026 idx=4, 2027 idx=5 handled by title match
    (("kurban", "eid al-adha", "sacrifice"), 5),
    (("15 july", "july 15", "15 temmuz", "democracy"), 6),
    (("30 august", "august 30", "30 ağustos", "victory day", "zafer"), 7),
    (("29 october", "october 29", "29 ekim", "republic day", "cumhuriyet"), 8),
]


def _parse_specific_date(question: str) -> date | None:
    m = _DMY_RE.search(question)
    if m:
        try:
            return date(int(m.group(3)), _MONTH_MAP[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            return None
    m = _MDY_RE.search(question)
    if m:
        try:
            return date(int(m.group(3)), _MONTH_MAP[m.group(1).lower()], int(m.group(2)))
        except ValueError:
            return None
    return None


def _format_year_holiday_list(year: int) -> str:
    list_cit = _LIST_2026 if year == 2026 else _LIST_2027
    lines = [f"The official public holidays in Turkey in **{year}** are [{list_cit}] [{_LAW_2429}]:"]
    for idx, (name, details, cit) in enumerate(HOLIDAY_SUMMARIES[year], 1):
        lines.append(f"{idx}. **{name}:** {details} [{cit}]")
    return "\n".join(lines)


def try_deterministic_holiday_answer(question: str) -> str | None:
    """2026/2027 resmî tatil listesi, belirli tarih tatil kontrolü veya belirli
    tarihli son başvuru günü sorularını %100 deterministik olarak yanıtlar.
    Eşleşmezse None döner (normal LLM/Cloud hattı çalışır)."""
    q = question.lower()
    is_holiday_q = any(w in q for w in ("holiday", "bayram", "tatil", "resmî", "resmi"))
    is_holiday_check_q = bool(
        re.search(
            r"(?:is\s+.*holiday|does\s+it\s+count\s+as\s+.*holiday|count\s+as\s+an?\s+official\s+public\s+holiday|official\s+public\s+holiday\??)",
            q,
        )
    )
    is_deadline_calc_q = any(
        w in q
        for w in (
            "submission deadline",
            "final deadline",
            "exact submission",
            "ended on",
            "announced on",
            "appeal",
            "medical report",
            "excuse",
        )
    ) or ("deadline" in q and not is_holiday_check_q)

    # 1. Belirli bir 2026/2027 tarihi içeren sorular (örn. "24 April 2026", "21 April 2027", "14 May 2027")
    d = _parse_specific_date(question)
    if d is not None and (is_holiday_q or is_deadline_calc_q):
        st = check_date_status(d)
        if is_deadline_calc_q and not is_holiday_check_q:
            if "medical" in q or "report" in q:
                rule = PROCEDURES[1]
            elif "excuse" in q:
                rule = PROCEDURES[2]
            else:
                rule = PROCEDURES[0]
            calc = add_business_days(d, rule.business_days)
            skipped_str = ", ".join(
                f"{s['date'].strftime('%d %B %Y')} ({s['reason']})" for s in calc["skipped"]
            )
            ans = (
                f"Under the current ACTIVE regulation, **{rule.label.split(' (')[0]}** must be submitted within "
                f"**{rule.business_days} business days** ({rule.summary}) [{rule.citation}]. "
                f"Starting from **{d.strftime('%A, %d %B %Y')}**, the exact submission deadline is "
                f"**{calc['deadline'].strftime('%A, %d %B %Y')}** [{st['citation']}] [{_LAW_2429}]."
            )
            if skipped_str:
                ans += f"\n\n**Skipped non-business days:** {skipped_str}."
            break_hits = [
                (row["date"], ACADEMIC_BREAK_DATES[row["date"]])
                for row in calc["trace"]
                if row["date"] in ACADEMIC_BREAK_DATES and row["action"].startswith("Counted")
            ]
            if break_hits:
                dates_txt = ", ".join(dt.strftime("%d %B %Y") for dt, _ in break_hits)
                brk_name, brk_cit = break_hits[0][1]
                ans += (
                    f"\n\n**HITL Verification Note:** {dates_txt} fall on AGU's *{brk_name}* [{brk_cit}]. "
                    f"Because university mid-term breaks are not statutory public holidays under Law No. 2429, "
                    f"they are counted as business days above; please confirm with the **YDYO Directorate / Student Affairs** "
                    f"whether administrative offices remain open for submissions on those days."
                )
            return ans

        if st["is_business_day"] and st["kind"] == "Business Day":
            return (
                f"**No.** **{d.strftime('%A, %d %B %Y')}** does **not** count as an official public holiday in Turkey; "
                f"it counts as a **regular business day** when calculating deadlines. "
                f"{st['detail']} [{st['citation']}] [{_LAW_2429_M2}]."
            )
        return (
            f"**{d.strftime('%A, %d %B %Y')}**: **{st['kind']}** — "
            f"{st['detail']} [{st['citation']}] [{_LAW_2429_M2}]."
        )

    # 2. 29 Ekim / Cumhuriyet Bayramı (yıl bağımsız Kanun 2429 kuralı)
    if any(k in q for k in ("october 29", "29 october", "29 ekim", "republic day")) and is_holiday_q and not _YEAR_2627_RE.search(q):
        return (
            "Yes. **29 October (Republic Day / Cumhuriyet Bayramı)** is Turkey's national holiday; "
            "it starts at **13:00 on 28 October** and continues through **29 October** "
            "[ACTIVE · Kanun 2429 Ulusal Bayram ve Genel Tatiller · Madde 1 · p.2]."
        )

    years = sorted({int(y) for y in _YEAR_2627_RE.findall(question)})
    if not years or not is_holiday_q:
        return None

    # 3. 2026/2027 için belirli bir tatil adı sorulmuşsa (örn. "When is Kurban Bayramı in 2027?")
    named_hits: list[str] = []
    for keys, _ in _NAMED_HOLIDAY_KEYS:
        if any(k in q for k in keys):
            for yr in years:
                for name, details, cit in HOLIDAY_SUMMARIES[yr]:
                    if any(k in name.lower() for k in keys):
                        named_hits.append(f"**{name} ({yr}):** {details} [{cit}]")
    if named_hits:
        return "\n".join(dict.fromkeys(named_hits))

    # 4. 2026 ve/veya 2027 tüm resmî tatiller listesi
    sections = [_format_year_holiday_list(yr) for yr in years]
    return "\n\n".join(sections)

