"""Model/PDF gerektirmeyen birim testleri (parçalama, üst veri, atıf)."""

from src.agu_cite import (NO_ANSWER, build_label, expand_citations, extract_ids,
                          format_context, invalid_ids)
from src.agu_meta import (table_to_text, chunk_document, detect_mode, parse_filename, resolve_doc,
                          split_long)

REG_PAGES = [
    "Madde 10 – Devam zorunluluğu\n(1) Öğrenciler en az %80 devam eder.\n(2) Raporlu günler dahil.",
    "Madde 11 – Sağlık raporu\n(1) Rapor beş iş günü içinde teslim edilir.",
    "(3) Başvurular ilgili yarıyıl içinde yapılır.\nMadde 12 – Başarı notu\n(1) En az 70.\n"
    "Madde 13 – Not itirazı\n(1) İki iş günü içinde yazılı başvuru yapılır.\nMadde 5 uyarınca işlem yapılır.",
]


def test_parse_filename_status_year():
    d = parse_filename("Active_2026 İngilizce Hazırlık Programı.pdf")
    assert (d.status, d.year) == ("ACTIVE", 2026)
    d = parse_filename("Superseded_ydyo 2019.pdf")
    assert (d.status, d.year) == ("SUPERSEDED", 2019)
    d = parse_filename("Superseded_2018_2019_Akademik_Takvim.pdf")
    assert (d.status, d.year) == ("SUPERSEDED", 2018)
    assert parse_filename("test_note.txt").status == "UNTRUSTED"
    assert parse_filename("rastgele.pdf").status == "UNKNOWN"


def test_manifest_overrides(tmp_path):
    d = resolve_doc("Superseded_ÖĞRENCİ EL KİTABI son hali 29.09.25.pdf",
                    {"Superseded_ÖĞRENCİ EL KİTABI son hali 29.09.25.pdf":
                     {"file": "x", "status": "superseded", "year": "2025", "title": "El Kitabı 2025-2026"}})
    assert (d.status, d.year, d.title) == ("SUPERSEDED", 2025, "El Kitabı 2025-2026")


def test_madde_chunking_labels_and_pages():
    mode, chunks = chunk_document(REG_PAGES)
    assert mode == "madde"
    assert [c.label for c in chunks] == ["Madde 10", "Madde 11", "Madde 11", "Madde 12", "Madde 13"]
    m11 = [c for c in chunks if c.label == "Madde 11"]
    assert [c.page for c in m11] == [2, 3]            # sayfa sınırı: sayfa başına parça
    assert "(1) Rapor beş iş günü" in m11[0].text and "(3) Başvurular" in m11[1].text
    assert "Madde 5 uyarınca" in chunks[-1].text       # satır başı atıf yeni madde sayılmaz


def test_section_mode():
    pages = ["1.6 Devam\nMetin bir.\n1.7 Devamsızlık\nMetin iki.\n5.3 Sonuçlar ve itirazlar\nMetin üç."]
    mode, chunks = chunk_document(pages)
    assert mode == "section"
    assert [c.label.split()[0] for c in chunks] == ["§1.6", "§1.7", "§5.3"]


def test_page_mode_fallback():
    mode, chunks = chunk_document(["Sadece düz metin.", "İkinci sayfa."])
    assert mode == "page" and [c.page for c in chunks] == [1, 2]


def test_long_article_is_split_not_lost():
    long_text = "Madde 1 – Uzun\n" + ("kelime " * 800)
    pages = [long_text, "Madde 2 – A\nx\nMadde 3 – B\ny"]
    _, chunks = chunk_document(pages, max_chars=500, overlap=50)
    m1 = [c for c in chunks if c.label == "Madde 1"]
    assert len(m1) > 1 and [c.part for c in m1] == list(range(len(m1)))
    assert all(len(c.text) <= 500 for c in m1)


def test_split_long_terminates():
    assert split_long("a" * 5000, 100, 99)  # aşırı overlap sonsuz döngü yapmamalı


LABELS = {"C1": build_label("ACTIVE", 2026, "YDYO Yönergesi", "Madde 13", 9),
          "C2": build_label("SUPERSEDED", 2019, "YDYO Yönetmeliği", "Madde 8", 7)}


def test_expand_and_validate():
    raw = "CONFLICT DETECTED: eski 5 gün [C2], geçerli 2 gün [C1, C3]."
    assert extract_ids(raw) == ["C2", "C1", "C3"]
    assert invalid_ids(raw, LABELS) == ["C3"]
    out = expand_citations(raw, LABELS)
    assert "[ACTIVE · 2026 YDYO Yönergesi · Madde 13 · p.9]" in out
    assert "UNVERIFIED CITATION C3" in out


def test_model_cannot_invent_article_numbers():
    raw = "İtiraz süresi Madde 99'da iki gündür."  # kimliksiz: atıfsız sayılır
    assert extract_ids(raw) == []


def test_format_context_contains_ids():
    ctx = format_context([{"id": "C1", "status": "ACTIVE", "title": "T", "label": "Madde 1",
                           "page": 1, "content": "metin"}])
    assert ctx.startswith("[C1] status=ACTIVE")
    assert NO_ANSWER.startswith("This information")


def test_double_extension_and_uppercase_prefix():
    d = parse_filename("SUPERSEDED_2024_YDYO_Handbook.pdf.pdf")
    assert (d.status, d.year, d.title) == ("SUPERSEDED", 2024, "2024 YDYO Handbook")
    d = parse_filename("SUPERSEDED_2019_Turkiye_Resmi_Tatiller_Listesi.PDF.pdf")
    assert (d.status, d.year) == ("SUPERSEDED", 2019) and ".pdf" not in d.title.lower()


def test_gecici_madde_is_not_merged_into_last_madde():
    pages = ["MADDE 17- Yürürlük\nmetin\nMADDE 18- Yürütme\nRektör yürütür.",
             "GEÇİCİ MADDE 1 - İntibak\nilk geçici hüküm\nGeçici Madde 2 - Başka\nikinci"]
    pages[0] = "MADDE 16- x\ny\n" + pages[0]
    _, chunks = chunk_document(pages)
    labels = [c.label for c in chunks]
    assert "Geçici Madde 1" in labels and "Geçici Madde 2" in labels
    m18 = next(c for c in chunks if c.label == "Madde 18")
    assert "intibak" not in m18.text.lower()


def test_letter_spaced_madde_heading():
    pages = ["MADDE 1 – a\nx\nM A D D E  2  –  (1) b\ny\nMADDE 3 – c\nz"]
    _, chunks = chunk_document(pages)
    assert [c.label for c in chunks] == ["Madde 1", "Madde 2", "Madde 3"]


def test_chunk_never_crosses_a_page_boundary():
    pages = ["MADDE 1 – a\nb\nMADDE 2 – c\nd\nMADDE 3 – " + ("x " * 100), "(5) beş işgünü içinde\nMADDE 4 – y"]
    _, ch = chunk_document(pages, max_chars=120, overlap=10)
    hit = [c for c in ch if "beş işgünü" in c.text]
    assert hit and hit[0].page == 2 and hit[0].label == "Madde 3"
    assert all(("x x" not in c.text) or c.page == 1 for c in ch)


def test_label_does_not_duplicate_year():
    assert build_label("ACTIVE", 2026, "2026 YDYO Handbook", "§1.7", 3) == "ACTIVE · 2026 YDYO Handbook · §1.7 · p.3"


def test_table_rows_keep_event_and_dates_together():
    table = [["GÜZ YARIYILI", "", ""], ["", "Başlangıç Tarihi", "Bitiş Tarihi"],
             ["Dersten\nÇekilme", "1 Aralık 2026", "3 Aralık 2026"], [None, None, None]]
    out = table_to_text(table).splitlines()
    assert out == ["GÜZ YARIYILI", "Başlangıç Tarihi | Bitiş Tarihi",
                   "Dersten Çekilme | 1 Aralık 2026 | 3 Aralık 2026"]


def test_threshold_suggestion():
    import importlib.util, pathlib
    spec = importlib.util.spec_from_file_location("agu_calibrate", pathlib.Path(__file__).resolve().parent.parent / "agu_calibrate.py")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    thr, msg = mod.suggest_threshold([0.62, 0.71, 0.58], [0.44, 0.31])
    assert thr == 0.51 and "ayrım var" in msg
    thr, msg = mod.suggest_threshold([0.45, 0.7], [0.5])
    assert thr is None and "AYRIM YOK" in msg


def test_chunks_start_at_line_boundaries():
    lines = [f"Etkinlik {i:02d} | {i} Ocak 2027 | {i + 1} Ocak 2027" for i in range(40)]
    text = "\n".join(lines)
    for overlap in (0, 80):
        for p in split_long(text, 300, overlap):
            assert p.splitlines()[0] in lines          # parça satır ortasından başlamaz


def test_chunk_params_table_vs_text():
    from src.agu_meta import chunk_params, is_table_doc
    assert is_table_doc("ACTIVE_2026_2027_AGU_Akademik_Takvim.pdf.pdf")
    assert is_table_doc("SUPERSEDED_2019_Turkiye_Resmi_Tatiller_Listesi.PDF.pdf")
    assert not is_table_doc("ACTIVE_Turkiye_Resmi_Tatiller_Kanun.pdf.pdf")
    assert chunk_params("X_Takvim.pdf") == (450, 0)
    assert chunk_params("X_Yonetmelik.pdf") == (1000, 100)


def test_expand_query_adds_turkish_terms_only_when_relevant():
    from src.agu_cite import expand_query
    q = expand_query("What is the attendance requirement and absence limit?")
    assert "devamsızlık" in q and q.startswith("What is the attendance")
    assert q.count("devam ") <= 1
    assert expand_query("What is the capital of France?") == "What is the capital of France?"
    assert "dersten çekilme" in expand_query("When is the withdrawal period?")


def test_system_prompt_enforces_english_answers_and_citations():
    from src.agu_cite import SYSTEM_PROMPT, glossary_hint, looks_non_english
    low = SYSTEM_PROMPT.lower()
    assert "always answer in english" in low
    assert "never reply in turkish" in low
    assert "cite the chunk id" in low
    assert looks_non_english("Kurban Bayramı 2027 yılında 16-19 Mayıs arasındadır [C1].") is True
    assert looks_non_english("Kurban Bayramı is on 16-19 May 2027 [C1].") is False
    # Tek bir alıntı kelime gereksiz çeviri çağrısını tetiklememeli
    assert looks_non_english("The student receives NA (devamsızlık) [C1].") is False
    assert "dersten çekilme" in glossary_hint("When is the course withdrawal period?")
    # Parantezli (C1) atıfları da genişletilmeli
    out = expand_citations("Rule applies (C1).", LABELS)
    assert "[ACTIVE · 2026 YDYO Yönergesi · Madde 13 · p.9]" in out


def test_citation_format_includes_doc_section_and_page():
    # Belge adı + madde/bölüm + sayfa
    lbl_art = build_label("ACTIVE", 2026, "YDYO Yönergesi 2026", "Madde 10", 3)
    assert lbl_art == "ACTIVE · YDYO Yönergesi 2026 · Madde 10 · p.3"
    lbl_sec = build_label("SUPERSEDED", 2024, "AGÜ El Kitabı 2024/25", "§1.7 DEVAMSIZLIK", 25)
    assert lbl_sec == "SUPERSEDED · AGÜ El Kitabı 2024/25 · §1.7 DEVAMSIZLIK · p.25"
    # Sayfa kipindeki belgelerde (label boş) çift ayırıcı oluşmamalı
    lbl_pg = build_label("ACTIVE", 2027, "Resmi Tatiller Listesi 2027", "", 1)
    assert lbl_pg == "ACTIVE · Resmi Tatiller Listesi 2027 · p.1"
    assert "·  ·" not in lbl_pg


def test_preceding_article_title_attaches_to_next_madde():
    pages = [
        "Amaç\nMADDE 1- Yönergenin amacı.\n"
        "Ders Yükü\nMADDE 9- (1) Normal ders yükü 30 AKTS'dir.\n"
        "(Değişik:SK-12/08/2026-22-04) Devam zorunluluğu\n"
        "MADDE 10- (1) Öğrenci en az %80 devam etmek zorundadır.\n"
        "Sınav Notlarına İtiraz\nMADDE 13- İki iş günü içinde itiraz edilir."
    ]
    mode, chunks = chunk_document(pages)
    assert mode == "madde"
    m9 = next(c for c in chunks if c.label == "Madde 9")
    m10 = next(c for c in chunks if c.label == "Madde 10")
    m13 = next(c for c in chunks if c.label == "Madde 13")
    assert "Devam zorunluluğu" not in m9.text
    assert m10.text.startswith("(Değişik:SK-12/08/2026-22-04) Devam zorunluluğu")
    assert m13.text.startswith("Sınav Notlarına İtiraz")


def test_ocr_layout_groups_table_rows_and_prose():
    from src.agu_ingest import _layout_ocr_items
    items = [
        {"text": "Yılbaşı", "x0": 80, "y0": 150, "x1": 200, "y1": 180},
        {"text": "01 Ocak 2027", "x0": 850, "y0": 152, "x1": 1000, "y1": 182},
        {"text": "Cuma", "x0": 1200, "y0": 151, "x1": 1290, "y1": 181},
        {"text": "Cumhuriyet Bayramı", "x0": 80, "y0": 300, "x1": 340, "y1": 330},
        {"text": "29 Ekim 2027", "x0": 850, "y0": 302, "x1": 1000, "y1": 332},
    ]
    table_out = _layout_ocr_items(items, is_table=True).splitlines()
    assert table_out == [
        "Yılbaşı | 01 Ocak 2027 | Cuma",
        "Cumhuriyet Bayramı | 29 Ekim 2027",
    ]
    prose_out = _layout_ocr_items(items[:2], is_table=False)
    assert prose_out == "Yılbaşı 01 Ocak 2027"


def test_read_document_pages_triggers_ocr_for_empty_pdf(tmp_path, monkeypatch):
    from src import agu_ingest
    fake_pdf = tmp_path / "ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf"
    fake_pdf.write_bytes(b"%PDF-1.4")
    called = {}

    monkeypatch.setattr(agu_ingest, "read_pdf_pages", lambda p: [""])
    monkeypatch.setattr(
        agu_ingest,
        "ocr_pdf_pages",
        lambda p, idxs, is_table=False, scale=2.5: (
            called.update({"idxs": idxs, "is_table": is_table})
            or {0: "Yılbaşı | 01 Ocak 2027 | Cuma | 1 Gün"}
        ),
    )
    # pdfplumber açmaya çalışmasın diye basit bir sahte context manager
    import builtins
    real_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "pdfplumber":
            raise ImportError("mocked")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    pages = agu_ingest.read_document_pages(fake_pdf)
    assert called == {"idxs": [0], "is_table": True}
    assert "01 Ocak 2027" in pages[0]


def test_real_scanned_pdfs_extract_text_via_ocr():
    import pathlib
    import pytest
    from src.agu_ingest import read_document_pages

    p2027 = pathlib.Path("data/agu_pdfs/ACTIVE_2027_Turkiye_Resmi_Tatiller_Listesi.pdf.pdf")
    p2019 = pathlib.Path("data/agu_pdfs/SUPERSEDED_2019_YDYO_Handbook.pdf.pdf")
    if not (p2027.exists() and p2019.exists()):
        pytest.skip("Gerçek AGU PDF korpusu yok")

    pages_2027 = read_document_pages(p2027)
    assert len(pages_2027) == 1
    assert "01 Ocak 2027" in pages_2027[0]
    assert "29 Ekim 2027" in pages_2027[0]
    assert " | " in pages_2027[0]  # tablo satırları korunur

    pages_2019 = read_document_pages(p2019)
    assert len(pages_2019) == 1
    assert "Zoom" in pages_2019[0]
    assert "El Kitabı" in pages_2019[0]


def test_deterministic_deadline_calculator_2026_2027():
    from datetime import date
    from src.agu_calendar import add_business_days, check_date_status

    # 14 Mayıs 2027 (Cuma) + 2 iş günü (Madde 13): 15 Mayıs Cts, 16-19 Mayıs Kurban/19 Mayıs atlanır -> 21 Mayıs 2027 Cuma
    res = add_business_days(date(2027, 5, 14), 2)
    assert res["deadline"] == date(2027, 5, 21)
    skipped_dates = [s["date"] for s in res["skipped"]]
    assert date(2027, 5, 16) in skipped_dates and date(2027, 5, 19) in skipped_dates

    # 24 Nisan 2026 resmî tatil değil (normal iş günü); 23 Nisan resmî tatil
    apr24 = check_date_status(date(2026, 4, 24))
    apr23 = check_date_status(date(2026, 4, 23))
    assert apr24["is_business_day"] is True and apr24["kind"] == "Business Day"
    assert apr23["is_business_day"] is False and apr23["kind"] == "Official Public Holiday"

    # 28 Ekim 2026 (yarım gün arife) + 29 Ekim (Cumhuriyet Bayramı) atlanmalı
    oct27 = add_business_days(date(2026, 10, 27), 2, skip_half_days=False)
    assert oct27["deadline"] == date(2026, 10, 30)  # 28 (BD1, half-day), 29 (skip), 30 (BD2)
    oct27_skip = add_business_days(date(2026, 10, 27), 2, skip_half_days=True)
    assert oct27_skip["deadline"] == date(2026, 11, 2)  # 28, 29, 31, 1 atlanır -> 30 (BD1), 2 Kas (BD2)


def test_deterministic_holiday_qa_and_ocr_normalization():
    from src.agu_calendar import try_deterministic_holiday_answer
    from src.agu_ingest import _normalize_ocr_text

    # OCR temizleme doğrulaması
    cleaned = _normalize_ocr_text("Rarnazan Bayramıl | 9-11 Mart 2027 | Curna | 4 Cün | ı Mayıs 2027")
    assert "Ramazan Bayramı" in cleaned and "Cuma" in cleaned and "4 Gün" in cleaned and "1 Mayıs 2027" in cleaned

    # 2027 tam tatil listesi: 9 resmi tatil eksiksiz, doğru eşleşmeli ve kaynaklı
    ans_2027 = try_deterministic_holiday_answer("What are the official public holidays in Turkey in 2027?")
    assert ans_2027 is not None
    assert "9–11 March 2027" in ans_2027 and "Ramazan Bayramı" in ans_2027
    assert "23 April 2027" in ans_2027 and "16–19 May 2027" in ans_2027
    assert "29 October 2027" in ans_2027
    assert "Resmi Tatiller Listesi 2027" in ans_2027 and "Kanun 2429" in ans_2027

    # 24 Nisan 2026 kontrolü
    ans_apr24 = try_deterministic_holiday_answer("Is 24 April 2026 an official public holiday in Turkey?")
    assert ans_apr24 is not None and "not" in ans_apr24.lower() and "23 April 2026" in ans_apr24

    # 14 Mayıs 2027 itiraz son günü
    ans_may14 = try_deterministic_holiday_answer(
        "If an exam grade is announced on 14 May 2027, how many business days do I have to appeal?"
    )
    assert ans_may14 is not None and "21 May 2027" in ans_may14 and "Madde 13" in ans_may14

    # Kapsam dışı veya normal yönetmelik sorularında None dönmeli
    assert try_deterministic_holiday_answer("How much are the dormitory fees?") is None
    assert try_deterministic_holiday_answer("What is the attendance requirement?") is None
