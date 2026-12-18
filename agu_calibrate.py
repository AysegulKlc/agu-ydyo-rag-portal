"""Eşik kalibrasyonu: her soru için en iyi ACTIVE / SUPERSEDED benzerlik skorunu yazdırır.

Kullanım (önce `python -m src.agu_ingest` ile veritabanını doldurun):
    python agu_calibrate.py

İlgili sorulardaki en düşük "en iyi ACTIVE skoru" ile ilgisiz sorulardaki en yüksek skoru
karşılaştırır ve aralarına bir eşik önerir. Kendi sorularınızı aşağıdaki listelere ekleyin.
"""

import os

# Eşikleri sıfırla (agu_rag içe aktarılmadan ÖNCE ayarlanmalı): ham skorları görmek için
os.environ["AGU_MIN_ACTIVE"] = "0"
os.environ["AGU_MIN_SUPERSEDED"] = "0"

RELEVANT = [
    "I received a medical report during the semester. Within how many days and where must I submit it?",
    "How many days do I have to appeal an exam grade after the grades are announced?",
    "What is the attendance requirement and absence limit in the preparatory program?",
    "When is the course withdrawal period in the Fall semester 2026-2027?",
    "Is October 29 a national holiday and when does it start?",
    "Is 24 April 2026 an official public holiday?",
]
IRRELEVANT = [
    "How much are the dormitory fees?",
    "What is on the cafeteria menu today?",
    "What is the capital of France?",
    "Can you recommend a good pizza place near campus?",
]


def suggest_threshold(relevant_best: list[float], irrelevant_best: list[float]) -> tuple[float | None, str]:
    """Saf fonksiyon: ilgili sorulardaki EN DÜŞÜK en-iyi skor ile ilgisiz sorulardaki EN YÜKSEK
    skor arasında boşluk varsa orta noktayı önerir; yoksa uyarır."""
    lo, hi = min(relevant_best), max(irrelevant_best)
    if lo > hi:
        return round((lo + hi) / 2, 2), f"ayrım var: ilgili ≥ {lo:.3f}, ilgisiz ≤ {hi:.3f}"
    return None, (f"AYRIM YOK: ilgili sorulardan biri {lo:.3f} aldı, ilgisizlerden biri {hi:.3f}. "
                  "Tek bir eşik yetmez; parça boyutunu/gömme metnini veya modeli gözden geçirin.")


def _best(res: dict, key: str):
    items = res[key]
    return (items[0]["score"], items[0]["label"] or "-", items[0]["page"], items[0]["doc_title"]) if items else (0.0, "-", 0, "-")


def main() -> None:
    from src.agu_rag import retrieve

    def run(questions):
        out = []
        for q in questions:
            res = retrieve(q)
            a, s = _best(res, "active"), _best(res, "superseded")
            print(f"  ACTIVE {a[0]:.3f} [{a[3][:34]} | {a[1]} | p.{a[2]}]   "
                  f"SUPERSEDED {s[0]:.3f} [{s[3][:30]} | {s[1]} | p.{s[2]}]\n    <- {q[:90]}")
            out.append(a[0])
        return out

    print("İLGİLİ sorular:")
    rel = run(RELEVANT)
    print("\nİLGİSİZ sorular:")
    irr = run(IRRELEVANT)
    thr, msg = suggest_threshold(rel, irr)
    print(f"\n{msg}")
    if thr is not None:
        print(f'Önerilen eşik: {thr}   ->  PowerShell:  $env:AGU_MIN_ACTIVE="{thr}"; $env:AGU_MIN_SUPERSEDED="{thr}"')


if __name__ == "__main__":
    main()
