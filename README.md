# AGU YDYO Regulation & SOP Decision Portal

Abdullah Gül Üniversitesi (AGÜ) Yabancı Diller Yüksekokulu (YDYO) yönetmelik, öğrenci el kitabı, akademik takvim ve 2429 sayılı Ulusal Bayram ve Genel Tatiller Kanunu belgelerine dayalı, **tamamen yerel** (Foundry Local) çalışan hibrit RAG + deterministik iş günü/tatil karar destek portalı.

## Temel Özellikler

- **ACTIVE / SUPERSEDED / UNTRUSTED Ayrımı (`src/agu_store.py`, `src/agu_rag.py`):**
  - Yürürlükteki (`ACTIVE`) ve eski (`SUPERSEDED`) belgeler ayrı ayrı getirilir; `UNTRUSTED` kaynaklar asla bağlama dahil edilmez.
  - Benzerlik eşiğinin (`0.45`, `agu_calibrate.py` ile kalibre edilmiş) altında kalan kapsam dışı sorularda LLM çağrılmadan güvenli ret (`NO_ANSWER`) döner.
- **PDF Madde/Tablo Çıkarımı & Yerleşik OCR (`src/agu_ingest.py`, `src/agu_meta.py`):**
  - Yönetmelik/kanunlarda `Madde N` / `Geçici Madde N` (madde başlığı taşıma dahil), 2024 el kitabında `§N.M` bölüm, takvim ve tatil listelerinde `pdfplumber` satır-korumalı tablo çıkarımı (`etkinlik | başlangıç | bitiş`).
  - Taranmış/metinsiz PDF'ler (`ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf.pdf`, `SUPERSEDED_2019_YDYO_Handbook.pdf.pdf`) için Windows yerleşik **`Windows.Media.Ocr`** (Türkçe `tr`, satır/sütun hizalama + OCR normalizasyonu) ve **`pytesseract`** yedek OCR desteği.
  - 14/14 AGÜ PDF belgesinin tamamı eksiksiz indekslenir.
- **İngilizce Q&A & Kodla Doğrulanan Atıflar (`src/agu_cite.py`, `src/agu_rag.py`):**
  - Soru Türkçe veya İngilizce olsa da yanıtlar her zaman İngilizce üretilir; gerekirse atıf etiketlerini koruyan otomatik çeviri koruması devreye girer.
  - Model yalnızca kısa parça kimlikleri (`[C1]`, `[C2]`) yazar; belge adı, yıl, durum, madde/bölüm ve sayfa numarası kodla üst veriden genişletilir (`[ACTIVE · ... · Madde 13 · p.4]`).
- **Deterministik Tatil & İş Günü Hesaplayıcı (`src/agu_calendar.py`):**
  - Kanun 2429 + 2026 ve 2027 resmî tatil listelerine dayalı hafta sonu ve resmî tatil atlamalı iş günü hesaplama motoru (Madde 13: 2 iş günü not itirazı / 10 iş günü komisyon incelemesi; Madde 11: 5 iş günü sağlık raporu ve diğer mazeretler).
  - 2026/2027 resmî tatil listesi, belirli tarih tatil kontrolü (`24 April 2026`) ve belirli tarihe bağlı son başvuru günü (`14 May 2027` → `21 May 2027`) sorularını %100 deterministik, kaynaklı ve `<1 s` içinde yanıtlar.
- **3 Sekmeli Streamlit Portalı (`app_agu.py`):**
  - **Üst Banner:** Rol seçicisi (`Preparatory Student`, `Academic Advisor / Instructor`, `Student Affairs`) ve KVKK uyarı bandı.
  - **Assistant:** Soru çubuğu, 7 hızlı soru butonu, rol uyarlı İngilizce yanıtlar, `SUPERSEDED` karşılaştırma uyarısı ve açılır **Retrieved passages** paneli.
  - **Deadline calculator:** İnteraktif iş günü hesaplayıcısı, hazır tarih ön ayarları, gün-gün hesaplama izi ve 2026–2027 resmî tatil referans tablosu.
  - **Corpus & versions:** `db/rag.db` içindeki tüm 14 PDF belgesinin `ACTIVE` / `SUPERSEDED` rozetleri, yıl, sayfa aralığı ve parça sayısı görünümü.

## Kurulum

**Streamlit Community Cloud (Linux — hafif kurulum):**
```powershell
pip install -r requirements.txt
```
Foundry Local SDK kurulu değilse (veya `AGU_FORCE_CLOUD=1` ayarlandığında) portal otomatik olarak **Cloud Grounded Retrieval** kipine geçer ve önceden indekslenmiş `data/agu_chunks_preview.jsonl` + BM25 + deterministik tatil/iş günü motoruyla kesintisiz çalışır.

**Yerel Foundry Local kurulumu (Windows/macOS tam yerel LLM):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-local.txt
```

Yerel modeller (`src/config.py`):
- Gömme (embedding): `qwen3-embedding-0.6b`
- Sohbet (chat): `phi-3.5-mini`
- Model önbelleği: `foundry_local_data/model_cache/`

## Kullanım

1. **Parçalamayı gözle kontrol et (model gerekmez):**
   ```powershell
   python -m src.agu_ingest --inspect
   ```
2. **14 AGÜ PDF'ini SQLite (`db/rag.db`) veritabanına indeksle:**
   ```powershell
   python -m src.agu_ingest
   # Tek bir belgeyi güncellemek için:
   python -m src.agu_ingest --file ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf.pdf
   ```
3. **Streamlit portalını başlat:**
   ```powershell
   streamlit run app_agu.py
   ```
4. **Eşik kalibrasyonu ve tek soru skor inceleme:**
   ```powershell
   python agu_calibrate.py
   python agu_probe.py "What is the attendance requirement in the preparatory program?"
   ```

## Ortam Değişkenleri (İsteğe Bağlı)

- `AGU_MIN_ACTIVE` / `AGU_MIN_SUPERSEDED` (varsayılan `0.45`)
- `AGU_K_ACTIVE` (varsayılan `2`), `AGU_K_SUPERSEDED` (varsayılan `1`)
- `AGU_CONTEXT_CHUNK_CHARS` (varsayılan `600`), `AGU_MAX_TOKENS` (varsayılan `320`), `AGU_TEMPERATURE` (varsayılan `0.15`)

## Testler (`pytest`)

```powershell
python -m pytest -v
```

Toplam **40 birim ve entegrasyon testi** (model gerektirmez):
- `tests/test_agu_pure.py` (28 test): üst veri, madde/bölüm/tablo parçalama, OCR düzeni & normalizasyonu, gerçek taranmış 2 PDF OCR doğrulaması, atıf genişletme/doğrulama, İngilizce zorunluluğu ve deterministik 2026–2027 tatil/iş günü motoru.
- `tests/test_store_roundtrip.py` (1 test): geçici SQLite veritabanında `ACTIVE`/`SUPERSEDED`/`UNTRUSTED` ayrımı, idempotent yazma ve `list_documents()`.
- `tests/test_e2e_fake_models.py` (11 test): sahte modellerle çakışma bayrağı, `UNTRUSTED` dışlama, kapsam dışı ret, uydurma/eksik atıf tespiti, yıl bazlı `SUPERSEDED` tablo filtresi, Türkçe çıktı çeviri koruması, rol yönlendirmesi ve 3 sekmeli Streamlit `AppTest` doğrulaması.
