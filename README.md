# AGU YDYO Regulation & SOP Decision Portal

A hybrid Retrieval-Augmented Generation (RAG) and deterministic business-day / holiday decision support portal for the **Abdullah Gül University (AGU) School of Foreign Languages (YDYO)**. It is grounded in 14 official AGU regulation, student handbook, academic calendar, and Turkish Law No. 2429 (National Holidays and General Vacations) documents (2026–2027), running **fully locally** via Foundry Local with an automatic **Cloud Grounded Retrieval** fallback for Streamlit Community Cloud (Linux).

## Key Features

- **ACTIVE / SUPERSEDED / UNTRUSTED Separation (`src/agu_store.py`, `src/agu_rag.py`):**
  - Current (`ACTIVE`) and outdated (`SUPERSEDED`) documents are retrieved separately; `UNTRUSTED` sources are never included in retrieval or context.
  - Out-of-domain questions scoring below the calibrated threshold (`0.45`, tuned via `agu_calibrate.py`) are safely abstained (`NO_ANSWER`) without invoking the LLM.
- **Article/Table PDF Chunking & Built-in OCR (`src/agu_ingest.py`, `src/agu_meta.py`):**
  - Splits regulations and laws by `Madde N` / `Geçici Madde N` (carrying preceding article titles), the 2024 handbook by `§N.M` sections, and academic calendars / holiday lists with row-preserving `pdfplumber` table extraction (`event | start date | end date`).
  - Built-in OCR for scanned/image-only PDFs (`ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf.pdf` and `SUPERSEDED_2019_YDYO_Handbook.pdf.pdf`) using Windows **`Windows.Media.Ocr`** (Turkish `tr`, Y-coordinate table-row reconstruction, and OCR normalization) with a **`pytesseract`** fallback.
  - All 14/14 AGU PDF documents (314 chunks) are indexed cleanly into SQLite (`db/rag.db`) and exported to `data/agu_chunks_preview.jsonl`.
- **English-Only Q&A & Deterministic Citation Verification (`src/agu_cite.py`, `src/agu_rag.py`):**
  - Answers are always produced in English regardless of query or source language, backed by an automatic translation safeguard that preserves citation tags.
  - The model outputs only short chunk IDs (`[C1]`, `[C2]`); document status, title, year, article/section label, and exact page number are deterministically expanded in code (`[ACTIVE · ... · Madde 13 · p.4]`) and validated against hallucinated or missing citations.
- **Deterministic Holiday & Business-Day Calculator (`src/agu_calendar.py`):**
  - Grounded in Law No. 2429 and the official 2026 & 2027 Turkish holiday lists, skipping weekends and official public holidays (Madde 13: 2 business days for exam grade appeals / 10 business days for commission review; Madde 11: 5 business days for medical reports and other excuses).
  - Answers 2026/2027 official holiday lists, specific date holiday checks (e.g. `24 April 2026`), and date-specific deadline calculations (e.g. `14 May 2027` → `Friday, 21 May 2027`) deterministically with citations in `< 1 s`.
- **Dual Runtime Mode — Local & Cloud (`src/agu_rag.py`, `src/agu_cloud.py`, `src/foundry_client.py`):**
  - **Local Foundry LLM:** Uses local `qwen3-embedding-0.6b` + `phi-3.5-mini` over `db/rag.db` when Foundry Local SDK is installed and available.
  - **Cloud Grounded Retrieval:** Automatically activates when Foundry Local is unavailable (e.g. Streamlit Community Cloud on Linux) or when `AGU_FORCE_CLOUD=1` is set—loading all 14 pre-indexed documents from `data/agu_chunks_preview.jsonl` with EN→TR query expansion, Turkish stem-aware BM25 scoring, institutional stop-word filtering, and grounded English synthesis.
- **3-Tab Streamlit Decision Portal (`app_agu.py`):**
  - **Top Banner:** Inline role selector (`Preparatory Student`, `Academic Advisor / Instructor`, `Student Affairs`), live runtime mode badge (`Mode: Local Foundry LLM` or `Mode: Cloud Grounded Retrieval`), and a KVKK privacy notice banner.
  - **Assistant:** Single-line search bar with **Ask** button, role-aware English answers with inline `[ACTIVE/SUPERSEDED · Document · Article/Page]` citations, `SUPERSEDED` comparison notices, and expandable **Retrieved passages**.
  - **Deadline calculator:** Interactive business-day calculator with regulation presets, start-date holiday check, day-by-day calculation trace, and 2026–2027 official holiday reference table.
  - **Corpus & versions:** Live overview of all 14 indexed PDF documents with `ACTIVE` / `SUPERSEDED` status badges, year, page range, and chunk counts (reads from SQLite locally or `data/agu_chunks_preview.jsonl` in Cloud mode).

## Installation

**Streamlit Community Cloud (Linux — lightweight deployment):**
```bash
pip install -r requirements.txt
```
Set the main file path to `app_agu.py`. Without `foundry-local-sdk`, the app automatically runs in **Cloud Grounded Retrieval** mode using `data/agu_chunks_preview.jsonl` (no OCR or binary database required on Linux).

**Local Foundry Local setup (Windows/macOS — full local LLM):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-local.txt
```

Local models configured in `src/config.py`:
- Embedding model: `qwen3-embedding-0.6b`
- Chat model: `phi-3.5-mini`
- Model cache directory: `foundry_local_data/model_cache/`

## Usage

1. **Inspect PDF chunking without loading models:**
   ```powershell
   python -m src.agu_ingest --inspect
   ```
2. **Index all 14 AGU PDFs into SQLite (`db/rag.db`):**
   ```powershell
   python -m src.agu_ingest
   # Re-index a single PDF:
   python -m src.agu_ingest --file ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf.pdf
   ```
3. **Launch the Streamlit portal:**
   ```powershell
   streamlit run app_agu.py
   # Force Cloud Grounded mode locally:
   $env:AGU_FORCE_CLOUD="1"; streamlit run app_agu.py
   ```
4. **Calibrate similarity thresholds and inspect single-query scores:**
   ```powershell
   python agu_calibrate.py
   python agu_probe.py "What is the attendance requirement in the preparatory program?"
   ```

## Environment Variables (Optional)

- `AGU_FORCE_CLOUD`: Set to `1` to force **Cloud Grounded Retrieval** mode.
- `AGU_MIN_ACTIVE` / `AGU_MIN_SUPERSEDED`: Cosine similarity thresholds (default `0.45`).
- `AGU_CLOUD_MIN_SCORE`: Cloud BM25 normalized score threshold (default `0.35`).
- `AGU_K_ACTIVE` (default `2`), `AGU_K_SUPERSEDED` (default `1`).
- `AGU_CONTEXT_CHUNK_CHARS` (default `600`), `AGU_MAX_TOKENS` (default `320`), `AGU_TEMPERATURE` (default `0.15`).

## Tests (`pytest`)

```powershell
python -m pytest -v
```

**43 automated unit and integration tests** (no local LLM required):
- `tests/test_agu_pure.py` (28 tests): filename/manifest metadata, article/section/table chunking, preceding article title attachment, OCR layout & normalization, real scanned PDF OCR verification, citation expansion/validation, English-only enforcement, and deterministic 2026–2027 holiday/deadline calculation.
- `tests/test_store_roundtrip.py` (1 test): SQLite `ACTIVE`/`SUPERSEDED`/`UNTRUSTED` separation, idempotent ingestion, and `list_documents()`.
- `tests/test_e2e_fake_models.py` (14 tests): conflict detection, `UNTRUSTED` exclusion, out-of-domain abstention in both Local and Cloud modes, invented/missing citation flagging, year-aware `SUPERSEDED` table filtering, Turkish-to-English fallback translation, role-guided prompting, Cloud BM25 retrieval over real JSONL, and 3-tab Streamlit `AppTest` verification.
