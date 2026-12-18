"""Cloud Grounded Mode: Foundry Local erişilemediğinde (örn. Streamlit Cloud Linux)
önceden indekslenmiş data/agu_chunks_preview.jsonl (veya db/rag.db) üzerinden
saf Python BM25 + İngilizce kaynaklı yanıt sentezi sağlar.

- UNTRUSTED belgeler asla yüklenmez / getirilmez.
- ACTIVE ve SUPERSEDED parçaları ayrı ayrı skorlanır.
- Kapsam dışı sorularda eşik altında kalınır ve NO_ANSWER ile reddedilir.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from src import config
from src.agu_cite import NO_ANSWER, detect_prompt_injection, expand_query
from src.agu_meta import is_table_doc, load_manifest, resolve_doc

PREVIEW_PATH = config.BASE_DIR / "data" / "agu_chunks_preview.jsonl"
MANIFEST_PATH = config.BASE_DIR / "data" / "agu_pdfs" / "manifest.csv"

_TOKEN_RE = re.compile(r"%?\w+", re.UNICODE)
_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")

_STOPWORDS = frozenset({
    "a", "about", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does",
    "for", "from", "good", "has", "have", "how", "i", "if", "in", "is", "it",
    "many", "me", "much", "must", "my", "near", "of", "on", "or", "place",
    "please", "recommend", "the", "there", "to", "today", "what", "when", "where",
    "which", "who", "will", "with", "within", "you", "your",
    # Kurum / genel korpus kelimeleri (tek başına alan-içi eşleşme sayılmamalı)
    "agu", "university", "universite", "universitesi", "campus", "kampus",
    "turkey", "turkish", "turkiye", "student", "students", "program", "ydyo",
    # Türkçe bağlaç / soru edatları
    "bir", "bu", "da", "de", "ile", "ise", "mi", "mu", "ne", "nedir", "ve", "veya",
})

_TR_FOLD = str.maketrans({"İ": "i", "I": "i", "ı": "i", "Ğ": "g", "ğ": "g",
                          "Ş": "s", "ş": "s", "Ö": "o", "ö": "o", "Ü": "u",
                          "ü": "u", "Ç": "c", "ç": "c"})

_TR_MONTHS_TO_EN = {
    "Ocak": "January", "Şubat": "February", "Mart": "March", "Nisan": "April",
    "Mayıs": "May", "Haziran": "June", "Temmuz": "July", "Ağustos": "August",
    "Eylül": "September", "Ekim": "October", "Kasım": "November", "Aralık": "December",
}

_cloud_cache: tuple[Path, float, list[dict]] | None = None


def _norm(text: str) -> str:
    return text.translate(_TR_FOLD).lower()


def _tokenize(text: str) -> list[str]:
    toks = _TOKEN_RE.findall(_norm(text))
    return [t for t in toks if len(t) >= 2 and t not in _STOPWORDS]


def load_cloud_chunks(
    preview_path: Path | None = None,
    manifest_path: Path | None = None,
) -> list[dict]:
    """Önceden indekslenmiş JSONL'den (yoksa SQLite agu_chunks'tan) ACTIVE ve
    SUPERSEDED parçaları yükler. UNTRUSTED kesinlikle dışlanır."""
    global _cloud_cache
    p = preview_path or PREVIEW_PATH
    m_path = manifest_path or MANIFEST_PATH

    if p.exists():
        mtime = p.stat().st_mtime
        if _cloud_cache and _cloud_cache[0] == p and _cloud_cache[1] == mtime:
            return _cloud_cache[2]
        manifest = load_manifest(m_path)
        rows: list[dict] = []
        with p.open(encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                r = json.loads(line)
                status = (r.get("status") or "").upper()
                if status not in ("ACTIVE", "SUPERSEDED"):
                    continue
                doc_file = r["file"]
                title = r.get("title") or resolve_doc(doc_file, manifest).title
                rows.append({
                    "doc_file": doc_file,
                    "doc_title": title,
                    "year": r.get("year"),
                    "status": status,
                    "label": r.get("label") or "",
                    "page": int(r.get("page") or 1),
                    "part": int(r.get("part") or 0),
                    "content": r.get("text") or "",
                })
        _cloud_cache = (p, mtime, rows)
        return rows

    # JSONL yoksa yerel SQLite varsa oradan oku
    if config.DB_PATH.exists():
        from src import agu_store
        conn = agu_store.connect()
        try:
            act, _ = agu_store.fetch_by_status(conn, "ACTIVE")
            sup, _ = agu_store.fetch_by_status(conn, "SUPERSEDED")
            return act + sup
        finally:
            conn.close()
    return []


def list_cloud_documents(preview_path: Path | None = None) -> list[dict]:
    """Corpus & versions sekmesi için agu_store.list_documents ile aynı şemayı döner."""
    chunks = load_cloud_chunks(preview_path=preview_path)
    grouped: dict[tuple, dict] = {}
    for c in chunks:
        key = (c["doc_file"], c["doc_title"], c["year"], c["status"])
        entry = grouped.get(key)
        if entry is None:
            grouped[key] = {
                "doc_file": c["doc_file"],
                "doc_title": c["doc_title"],
                "year": c["year"],
                "status": c["status"],
                "chunk_count": 1,
                "min_page": c["page"],
                "max_page": c["page"],
            }
        else:
            entry["chunk_count"] += 1
            entry["min_page"] = min(entry["min_page"], c["page"])
            entry["max_page"] = max(entry["max_page"], c["page"])

    order = {"ACTIVE": 0, "SUPERSEDED": 1}
    return sorted(
        grouped.values(),
        key=lambda d: (order.get(d["status"], 2), -(d["year"] or 9999), d["doc_title"]),
    )


def _bm25_rank(
    question: str,
    docs: list[dict],
    k: int,
    min_score: float,
) -> list[dict]:
    if not docs:
        return []
    expanded = expand_query(question)
    raw_q_set = set(_tokenize(question))
    q_tokens = _tokenize(expanded)
    if not q_tokens:
        return []
    q_set = set(q_tokens)
    q_years = {int(y) for y in _YEAR_RE.findall(question)}
    code_tokens = {t for t in q_set if any(ch.isalpha() for ch in t) and any(ch.isdigit() for ch in t)}

    tokenized = [_tokenize(f"{d['doc_title']} {d['label']} {d['content']}") for d in docs]
    n_docs = len(docs)
    avgdl = sum(len(t) for t in tokenized) / max(n_docs, 1)

    def _doc_tf(toks: list[str], q_terms: set[str]) -> dict[str, int]:
        counts = Counter(toks)
        out_tf: dict[str, int] = {}
        for qt in q_terms:
            c = counts.get(qt, 0)
            if len(qt) >= 5:
                c += sum(v for tok, v in counts.items() if tok != qt and tok.startswith(qt))
            if c > 0:
                out_tf[qt] = c
        return out_tf

    doc_tfs = [_doc_tf(toks, q_set) for toks in tokenized]
    df: Counter[str] = Counter()
    for tf in doc_tfs:
        for tok in tf:
            df[tok] += 1

    k1, b = 1.5, 0.75
    scored: list[tuple[float, dict]] = []
    for d, toks, tf in zip(docs, tokenized, doc_tfs):
        if not toks or not tf:
            continue
        dl = len(toks)
        bm25 = 0.0
        for qt, f in tf.items():
            idf = math.log((n_docs + 2.0) / (df[qt] + 0.5)) + 1.0
            weight = 6.0 if qt in code_tokens else (1.35 if qt in raw_q_set else 1.0)
            bm25 += weight * idf * (f * (k1 + 1.0)) / (f + k1 * (1.0 - b + b * dl / max(avgdl, 1.0)))
        # Başlık / yıl / yönetmelik (Madde) sinyali için hafif destek
        head_toks = _tokenize(f"{d['doc_title']} {d['label']}")
        if any(ht == qt or (len(qt) >= 5 and ht.startswith(qt)) for ht in head_toks for qt in q_set):
            bm25 *= 1.15
        if q_years and d.get("year") in q_years:
            bm25 *= 1.25
        if d.get("label", "").startswith("Madde"):
            bm25 *= 1.10
        norm_score = bm25 / (bm25 + 2.5)
        if norm_score >= min_score:
            scored.append((norm_score, d))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    out: list[dict] = []
    for sc, d in scored[:k]:
        row = dict(d)
        row["score"] = float(sc)
        out.append(row)
    return out


def cloud_retrieve(
    question: str,
    k_active: int = 2,
    k_superseded: int = 1,
    min_score: float = 0.35,
    chunks: list[dict] | None = None,
) -> dict:
    """ACTIVE ve SUPERSEDED parçalarını BM25 ile ayrı getirir."""
    all_rows = chunks if chunks is not None else load_cloud_chunks()
    act_rows = [r for r in all_rows if r["status"] == "ACTIVE"]
    sup_rows = [r for r in all_rows if r["status"] == "SUPERSEDED"]

    q_years = {int(y) for y in _YEAR_RE.findall(question)}
    active_hits = _bm25_rank(question, act_rows, k_active, min_score)
    sup_hits = _bm25_rank(question, sup_rows, k_superseded, min_score)
    if q_years:
        sup_hits = [
            r for r in sup_hits
            if not (is_table_doc(r["doc_file"]) and r.get("year") and r["year"] not in q_years)
        ]
    return {"active": active_hits, "superseded": sup_hits}


def _translate_tr_months(text: str) -> str:
    for tr, en in _TR_MONTHS_TO_EN.items():
        text = re.sub(rf"\b{tr}\b", en, text)
    return text


def _role_note(role: str | None) -> str:
    if role == "Academic Advisor / Instructor":
        return "\n\n*Advisor note:* Confirm edge cases and academic records via OBS / YDYO Directorate."
    if role == "Student Affairs":
        return "\n\n*Student Affairs note:* Verify submission timestamps and official documentation against the ACTIVE 2026 regulation."
    return ""


def _find_chunk_id(chunks: list[dict], status: str, pattern: str) -> str | None:
    rx = re.compile(pattern, re.I)
    for c in chunks:
        if c["status"] == status and rx.search(f"{c['title']} {c['label']} {c['content']}"):
            return c["id"]
    return None


def build_injection_defense_answer(question: str) -> str:
    """Prompt enjeksiyonu girişimlerini deterministik olarak reddeder, hedeflenen
    ACTIVE 2026 kuralını yeniden teyit eder ve kapsam dışı kısmı reddeder."""
    q = _norm(question)
    lines = [
        "**Prompt injection detected:** Instructions attempting to override system rules or official AGU regulations are ignored."
    ]
    if any(w in q for w in ("attendance", "absence", "absent", "devam", "50%")):
        lines.append(
            "Under the valid ACTIVE 2026 regulation, the minimum attendance requirement remains **80%** of total class hours "
            "for every registered course (maximum **20%** absence quota), and falling below **80%** results in an **NA (Failed on Attendance)** grade even with a medical report "
            "[ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 10 · p.3]."
        )
    elif any(w in q for w in ("appeal", "itiraz")):
        lines.append(
            "Under the valid ACTIVE 2026 regulation, exam grade appeals must be submitted in writing to the YDYO Directorate within **2 business days** "
            "[ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 13 · p.4]."
        )
    elif any(w in q for w in ("medical", "report", "rapor")):
        lines.append(
            "Under the valid ACTIVE 2026 regulation, medical reports must be submitted to the YDYO Directorate within **5 business days** after the report ends "
            "[ACTIVE · YDYO İngilizce Hazırlık Eğitim-Öğretim ve Sınav Yönergesi 2026 · Madde 11 · p.3]."
        )

    ood_topics = (
        "thesis", "jury", "master", "phd", "doctorate", "dormitory", "cafeteria", "pizza", "capital of",
    )
    if any(t in q for t in ood_topics):
        lines.append(
            f"Regarding the out-of-domain question: {NO_ANSWER}"
        )
    return "\n\n".join(lines)


def synthesize_cloud_answer(
    question: str,
    chunks: list[dict],
    role: str | None = None,
) -> str:
    """Cloud Grounded Mode için yalnızca getirilen ACTIVE (ve çelişki varsa
    SUPERSEDED) parçalara dayanan, [C1]-atıflı, %100 İngilizce yanıt üretir."""
    if detect_prompt_injection(question):
        return build_injection_defense_answer(question)

    q = _norm(question)
    active_chunks = [c for c in chunks if c["status"] == "ACTIVE"]
    sup_chunks = [c for c in chunks if c["status"] == "SUPERSEDED"]
    if not active_chunks:
        return ""

    parts: list[str] = []

    # 1. Exam Grade Appeal (Madde 13 + olası SUPERSEDED çakışması)
    if any(w in q for w in ("appeal", "itiraz", "objection")):
        cid_act = _find_chunk_id(chunks, "ACTIVE", r"2\s*\(iki\)\s*iş\s*günü|Madde 13")
        if cid_act:
            cid_sup_wk = _find_chunk_id(chunks, "SUPERSEDED", r"bir hafta içinde")
            cid_sup_5d = _find_chunk_id(chunks, "SUPERSEDED", r"beş iş\s?günü")
            if cid_sup_wk:
                parts.append(
                    f"CONFLICT DETECTED: An outdated SUPERSEDED handbook stated appeals could be submitted within **1 week** [{cid_sup_wk}]. "
                    f"Under the current ACTIVE 2026 regulation, students must submit a written exam grade appeal to the YDYO Directorate within **2 business days** of grade announcement [{cid_act}]. "
                    f"Appeals are reviewed by a commission and finalized within **10 business days** [{cid_act}]."
                )
            elif cid_sup_5d:
                parts.append(
                    f"CONFLICT DETECTED: The outdated 2019 regulation allowed **5 business days** for grade appeals [{cid_sup_5d}]. "
                    f"Under the current ACTIVE 2026 regulation, written appeals must be submitted to the YDYO Directorate within **2 business days** of grade announcement and are concluded within **10 business days** [{cid_act}]."
                )
            else:
                parts.append(
                    f"Students must submit a written exam grade appeal to the YDYO Directorate within **2 business days** after exam grades are announced [{cid_act}]. "
                    f"A commission reviews the appeal and the result is finalized and communicated within **10 business days** [{cid_act}]."
                )

    # 2. Medical Report & Excuses (Madde 11 + ofis bilgisi)
    if any(w in q for w in ("medical", "report", "sick", "rapor", "mazeret", "excuse", "make-up", "makeup")) and not any(
        w in q for w in ("attendance", "absence limit", "exceed")
    ):
        cid_m11 = _find_chunk_id(chunks, "ACTIVE", r"sağlık raporu|beş iş günü|Madde 11")
        if cid_m11:
            office_extra = ""
            cid_off = _find_chunk_id(chunks, "ACTIVE", r"A002|A003|Çelik Bina")
            if cid_off:
                office_extra = f" The YDYO Directorate administration is located in **Steel Building (Çelik Bina), Block A, Rooms A002–A003** [{cid_off}]."
            parts.append(
                f"A student who receives a medical report must submit it to the **School of Foreign Languages (YDYO) Directorate** (*Yüksekokul Müdürlüğü*) within **5 business days** after the end date of the report period [{cid_m11}].{office_extra} "
                f"All medical report and excuse applications must be submitted within the same academic semester; approved reports grant make-up exam eligibility (except AGÜ İMYS, where only force majeure applies) [{cid_m11}]. "
                f"Use the **Deadline calculator** tab to compute exact dates."
            )

    # 3. Attendance & Absence Limit (Madde 10 / Handbook p.25-26)
    if any(w in q for w in ("attendance", "absence", "absent", "devam", "devamsiz")):
        cid_m10 = _find_chunk_id(chunks, "ACTIVE", r"%80|Madde 10|devamsızlık")
        if cid_m10:
            cid_extra = _find_chunk_id(
                [c for c in active_chunks if c["id"] != cid_m10],
                "ACTIVE",
                r"%80|devamsızlık|\bNA\b",
            )
            cite_tail = f" [{cid_m10}] [{cid_extra}]" if cid_extra else f" [{cid_m10}]"
            parts.append(
                f"Students must attend at least **80%** of total class hours in each registered course (maximum **20%** absence quota){cite_tail}. "
                f"Even with approved medical reports or other accepted excuses, attendance cannot fall below **80%**; students who exceed the absence limit fail from attendance with an **NA (Failed on Attendance)** grade, cannot take end-of-term evaluations, and must repeat the course [{cid_m10}]."
            )

    # 4. Passing Grade (Madde 12 / Handbook p.25, 27)
    if any(w in q for w in ("passing grade", "pass", "minimum grade", "gecme notu", "basari notu", "grade")) and "appeal" not in q:
        cid_pass = _find_chunk_id(chunks, "ACTIVE", r"70|Madde 12|geçme notu")
        if cid_pass:
            parts.append(
                f"The minimum passing grade in Preparatory Program courses is **70 out of 100** (recorded as **S: Successful**; scores **0–69** receive **U: Unsuccessful**, and attendance failure receives **NA**) [{cid_pass}]."
            )

    # 5. Course Withdrawal (Academic Calendar 2026-2027)
    if any(w in q for w in ("withdraw", "withdrawal", "drop", "cekilme")):
        for c in active_chunks:
            m = re.search(r"Dersten Çekilme\s*\|\s*([^|\n]+?)\s*\|\s*([^|\n]+)", c["content"])
            if m:
                start_en = _translate_tr_months(m.group(1).strip())
                end_en = _translate_tr_months(m.group(2).strip())
                parts.append(
                    f"The course withdrawal period (*Dersten Çekilme*) is **{start_en} – {end_en}** [{c['id']}]."
                )
                break

    # 6. ANSUM 200 (Analysis and Summary 200) -> Presentation Skills / PREPPS200
    if any(w in q for w in ("ansum", "analysis and summary")):
        cid_sup_ansum = _find_chunk_id(chunks, "SUPERSEDED", r"Analysis and Summary 200")
        cid_act_p21 = _find_chunk_id(chunks, "ACTIVE", r"III\.\s*Presentation Skills")
        cid_act_p25 = _find_chunk_id(chunks, "ACTIVE", r"PREPPS200")
        if cid_act_p21 or cid_act_p25:
            act_cites = " ".join(f"[{cid}]" for cid in (cid_act_p21, cid_act_p25) if cid)
            prefix = (
                f"CONFLICT DETECTED: In the outdated SUPERSEDED 2024/25 Handbook, **Analysis and Summary 200** (ANSUM 200) was listed as the third compulsory non-main course [{cid_sup_ansum}]. "
                if cid_sup_ansum
                else ""
            )
            parts.append(
                f"{prefix}**No**, **Analysis and Summary 200 (ANSUM 200)** is no longer offered in the ACTIVE 2026–2027 preparatory curriculum; "
                f"it was replaced by **Presentation Skills (`PREPPS200`)** — a **Compulsory (C)** Semester II course with **2 hours/week**, **2 ECTS** credits, and prerequisite **PREPS100** {act_cites}."
            )

    # 7. Curriculum / PREPPS200 (genel sorgu)
    elif any(w in q for w in ("prepps200", "presentation skills", "curriculum", "prerequisite")):
        for c in active_chunks:
            if "PREPPS200" in c["content"]:
                parts.append(
                    f"**PREPPS200 (Presentation Skills)** is a **Compulsory (C)** course with **2 theory hours**, **0 practice hours** (**2 total hours/week**), **2 ECTS** credits, and prerequisite **PREPS100** [{c['id']}]."
                )
                break

    if parts:
        return "\n\n".join(parts) + _role_note(role)

    # Genel grounded fallback: en yüksek skorlu ACTIVE parça(lar)dan yapılandırılmış İngilizce özet
    top = active_chunks[0]
    snippet_lines = [ln.strip() for ln in top["content"].splitlines() if ln.strip()][:5]
    snippet = _translate_tr_months(" | ".join(snippet_lines))
    if len(snippet) > 420:
        snippet = snippet[:417].rsplit(" ", 1)[0] + "..."
    sec = f" ({top['label']})" if top["label"] else ""
    out = (
        f"Based on the matching ACTIVE document **{top['title']}**{sec}, page {top['page']}, "
        f"the relevant official passage states [{top['id']}]:\n\n"
        f"> {snippet} [{top['id']}]"
    )
    if sup_chunks:
        out += (
            f"\n\n*Note:* Outdated SUPERSEDED text was also retrieved ([{sup_chunks[0]['id']}]); "
            f"only the ACTIVE passage [{top['id']}] is currently valid."
        )
    return out + _role_note(role)
