"""AGU asistanı: ACTIVE/SUPERSEDED ayrı getirme + atıflı cevap + doğrulama.

İki çalışma kipi desteklenir (otomatik seçim):
- Local Foundry LLM: Foundry Local SDK erişilebilir ve yerel db/rag.db mevcutsa
  qwen3-embedding-0.6b + phi-3.5-mini ile tam yerel RAG çalışır.
- Cloud Grounded Retrieval: Foundry Local erişilemezse (ör. Streamlit Community
  Cloud Linux) veya AGU_FORCE_CLOUD=1 ayarlandıysa çökmeden otomatik olarak
  önceden indekslenmiş data/agu_chunks_preview.jsonl + BM25 + deterministik
  tatil/iş günü motoruyla İngilizce, kaynak referanslı yanıt üretilir.
"""

from __future__ import annotations

import os
import re
import time

import numpy as np

from src import agu_store, config
from src.agu_calendar import try_deterministic_holiday_answer
from src.agu_cite import (
    NO_ANSWER,
    SYSTEM_PROMPT,
    build_label,
    detect_prompt_injection,
    expand_citations,
    expand_query,
    extract_ids,
    format_context,
    glossary_hint,
    invalid_ids,
    looks_non_english,
)
from src.agu_cloud import build_injection_defense_answer, cloud_retrieve, synthesize_cloud_answer
from src.agu_meta import is_table_doc
from src.foundry_client import get_chat_client, get_embedding_client, is_foundry_available

# Kalibre edilmiş varsayılan eşik: config.MIN_SCORE_THRESHOLD (0.45).
_DEFAULT_MIN = getattr(config, "MIN_SCORE_THRESHOLD", 0.45)
MIN_ACTIVE = float(os.getenv("AGU_MIN_ACTIVE", _DEFAULT_MIN))
MIN_SUPERSEDED = float(os.getenv("AGU_MIN_SUPERSEDED", _DEFAULT_MIN))
K_ACTIVE = int(os.getenv("AGU_K_ACTIVE", "2"))
K_SUPERSEDED = int(os.getenv("AGU_K_SUPERSEDED", "1"))
MAX_CONTEXT_CHARS_PER_CHUNK = int(os.getenv("AGU_CONTEXT_CHUNK_CHARS", "600"))
MAX_TOKENS = int(os.getenv("AGU_MAX_TOKENS", "320"))
TEMPERATURE = float(os.getenv("AGU_TEMPERATURE", "0.15"))
CLOUD_MIN_SCORE = float(os.getenv("AGU_CLOUD_MIN_SCORE", "0.35"))

_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")

ROLE_HINTS: dict[str, str] = {
    "Preparatory Student": "Audience: Preparatory Student (focus on student obligations and clear steps).",
    "Academic Advisor / Instructor": "Audience: Academic Advisor / Instructor (focus on advising guidance and policy rules).",
    "Student Affairs": "Audience: Student Affairs staff (focus on administrative procedures, deadlines, and compliance).",
}

_chat = None
_embed = None
_local_failed = False


def _force_cloud() -> bool:
    return os.getenv("AGU_FORCE_CLOUD", "").strip().lower() in ("1", "true", "yes")


def get_runtime_mode() -> tuple[str, str]:
    """Aktif çalışma kipini döner: ('local', 'Local Foundry LLM') veya
    ('cloud', 'Cloud Grounded Retrieval')."""
    if _force_cloud() or _local_failed:
        return "cloud", "Cloud Grounded Retrieval"
    if _embed is not None:
        return "local", "Local Foundry LLM"
    if is_foundry_available() and config.DB_PATH.exists():
        return "local", "Local Foundry LLM"
    return "cloud", "Cloud Grounded Retrieval"


def _embed_client():
    """foundry_client.get_embedding_client() her çağrıda modeli yeniden hazırlar;
    istemciyi bir kez önbelleğe alırız."""
    global _embed
    if _embed is None:
        _embed = get_embedding_client()
    return _embed


def _cos(q: np.ndarray, m: np.ndarray) -> np.ndarray:
    return (m / np.linalg.norm(m, axis=1, keepdims=True)) @ (q / np.linalg.norm(q))


def _top(conn, status, qvec, k, min_score):
    rows, matrix = agu_store.fetch_by_status(conn, status)
    if not rows:
        return []
    scores = _cos(qvec, matrix)
    out = []
    for i in np.argsort(-scores)[:k]:
        if scores[i] >= min_score:
            r = rows[i]
            r["score"] = float(scores[i])
            out.append(r)
    return out


def _filter_superseded_for_year(question: str, rows: list[dict]) -> list[dict]:
    """Soru belirli bir yılı (örn. 2027) soruyorsa, başka bir yıla ait eski takvim/tatil
    tablosu (örn. 2024 Tatil Rehberi) çelişki değil farklı yıl verisidir; bağlama katılmaz."""
    years = {int(y) for y in _YEAR_RE.findall(question)}
    if not years:
        return rows
    return [
        r for r in rows
        if not (is_table_doc(r["doc_file"]) and r.get("year") and r["year"] not in years)
    ]


def retrieve(question: str) -> dict:
    global _local_failed
    mode, _ = get_runtime_mode()
    if mode == "cloud":
        return cloud_retrieve(question, K_ACTIVE, K_SUPERSEDED, CLOUD_MIN_SCORE)
    try:
        resp = _embed_client().generate_embedding(expand_query(question))
        qvec = np.asarray(resp.data[0].embedding, dtype=np.float32)
        conn = agu_store.connect()
        try:
            sup = _top(conn, "SUPERSEDED", qvec, K_SUPERSEDED, MIN_SUPERSEDED)
            return {
                "active": _top(conn, "ACTIVE", qvec, K_ACTIVE, MIN_ACTIVE),
                "superseded": _filter_superseded_for_year(question, sup),
            }
        finally:
            conn.close()
    except Exception:
        if _embed is not None:
            raise
        _local_failed = True
        return cloud_retrieve(question, K_ACTIVE, K_SUPERSEDED, CLOUD_MIN_SCORE)


def answer_query(question: str, role: str | None = None) -> dict:
    """Durumsuz (tek soru). Döner sözlük: answer, raw_answer, abstained,
    invalid_citations, uncited, has_superseded, chunks, latency, mode, mode_label."""
    global _chat, _local_failed
    t0 = time.perf_counter()
    question = question.strip()
    mode, mode_label = get_runtime_mode()
    base = {
        "raw_answer": "",
        "abstained": False,
        "invalid_citations": [],
        "uncited": False,
        "has_superseded": False,
        "chunks": [],
        "mode": mode,
        "mode_label": mode_label,
    }
    if not question:
        return {**base, "answer": "Please enter a question.", "latency": 0.0}

    # Deterministik Prompt Injection koruması (hem Local hem Cloud kipte LLM'den önce çalışır)
    if detect_prompt_injection(question):
        inj_ans = build_injection_defense_answer(question)
        return {
            **base,
            "answer": inj_ans,
            "raw_answer": inj_ans,
            "injection_detected": True,
            "deterministic": True,
            "latency": time.perf_counter() - t0,
        }

    found = retrieve(question)
    mode, mode_label = get_runtime_mode()
    base["mode"], base["mode_label"] = mode, mode_label

    if not found["active"]:
        return {**base, "answer": NO_ANSWER, "abstained": True,
                "latency": time.perf_counter() - t0}

    chunks, labels = [], {}
    for r in found["active"] + found["superseded"]:
        cid = f"C{len(chunks) + 1}"
        labels[cid] = build_label(r["status"], r["year"], r["doc_title"], r["label"], r["page"])
        chunks.append({
            "id": cid,
            "status": r["status"],
            "title": r["doc_title"],
            "label": r["label"],
            "page": r["page"],
            "content": r["content"],
            "score": r["score"],
            "year": r["year"],
            "doc_file": r["doc_file"],
        })

    # Deterministik 2026/2027 tatil ve belirli tarihli iş günü motoru (her iki kipte çalışır)
    det_answer = try_deterministic_holiday_answer(question)
    if det_answer is not None:
        return {
            **base,
            "answer": det_answer,
            "raw_answer": det_answer,
            "has_superseded": bool(found["superseded"]),
            "deterministic": True,
            "chunks": chunks,
            "latency": time.perf_counter() - t0,
        }

    # Cloud Grounded Mode (Foundry Local yok / erişilemiyor / AGU_FORCE_CLOUD=1)
    if mode == "cloud":
        raw = synthesize_cloud_answer(question, chunks, role=role)
        return {
            **base,
            "answer": expand_citations(raw, labels),
            "raw_answer": raw,
            "abstained": NO_ANSWER[:40] in raw,
            "invalid_citations": invalid_ids(raw, labels),
            "uncited": len(extract_ids(raw)) == 0 and NO_ANSWER[:40] not in raw,
            "has_superseded": bool(found["superseded"]),
            "chunks": chunks,
            "latency": time.perf_counter() - t0,
        }

    # Local Foundry LLM Mode
    try:
        if _chat is None:
            _chat = get_chat_client()
            if hasattr(_chat, "settings"):
                _chat.settings.max_tokens = MAX_TOKENS
                _chat.settings.temperature = TEMPERATURE
        ctx_chunks = [
            {**c, "content": c["content"][:MAX_CONTEXT_CHARS_PER_CHUNK]}
            for c in chunks
        ]
        hint = glossary_hint(question)
        hint_line = f"Turkish terms in context: {hint}\n" if hint else ""
        role_hint = ROLE_HINTS.get(role or "", "")
        role_line = f"{role_hint}\n" if role_hint else ""
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": (
                    f"CONTEXT:\n{format_context(ctx_chunks)}\n\n"
                    f"{hint_line}"
                    f"{role_line}"
                    f"QUESTION: {question}\n"
                    "Answer in clear, concise English using ONLY exact facts from CONTEXT and always include bracket citations like [C1]."
                ),
            },
        ]
        raw = _chat.complete_chat(messages).choices[0].message.content or ""
        if NO_ANSWER[:40] not in raw and looks_non_english(raw):
            tr_messages = [
                {
                    "role": "system",
                    "content": (
                        "Translate into concise English. Keep [C1], [C2] tags unchanged. "
                        "Do not add notes or repeat sentences."
                    ),
                },
                {"role": "user", "content": raw},
            ]
            translated = _chat.complete_chat(tr_messages).choices[0].message.content or ""
            if translated.strip():
                raw = translated.strip()
    except Exception:
        if _chat is not None:
            raise
        _local_failed = True
        mode, mode_label = get_runtime_mode()
        base["mode"], base["mode_label"] = mode, mode_label
        raw = synthesize_cloud_answer(question, chunks, role=role)

    return {
        **base,
        "answer": expand_citations(raw, labels),
        "raw_answer": raw,
        "abstained": NO_ANSWER[:40] in raw,
        "invalid_citations": invalid_ids(raw, labels),
        "uncited": len(extract_ids(raw)) == 0 and NO_ANSWER[:40] not in raw,
        "has_superseded": bool(found["superseded"]),
        "chunks": chunks,
        "latency": time.perf_counter() - t0,
    }
