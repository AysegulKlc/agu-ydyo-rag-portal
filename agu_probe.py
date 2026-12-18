"""Tek bir soru için getirilen parçaları göster (eşik olmadan, ham skorlarla).

Kullanım:
    python agu_probe.py "How many days do I have to appeal an exam grade?"
    python agu_probe.py --k 5 "What is the attendance requirement?"
    python agu_probe.py --threshold "..."     # güncel eşiklerle (AGU_MIN_*) çalıştır
Çıktıyı T1–T10 için doğru maddenin gelip gelmediğini ve Ek B'deki skorları kanıtlamak için kullanın.
"""

import argparse
import os

ap = argparse.ArgumentParser()
ap.add_argument("question", nargs="+")
ap.add_argument("--k", type=int, default=4, help="her durum için kaç parça")
ap.add_argument("--threshold", action="store_true", help="eşikleri sıfırlama")
args = ap.parse_args()
if not args.threshold:
    os.environ["AGU_MIN_ACTIVE"] = "0"
    os.environ["AGU_MIN_SUPERSEDED"] = "0"
os.environ["AGU_K_ACTIVE"] = str(args.k)
os.environ["AGU_K_SUPERSEDED"] = str(args.k)

from src.agu_cite import expand_query  # noqa: E402
from src.agu_rag import retrieve  # noqa: E402

question = " ".join(args.question)
print("Arama sorgusu:", expand_query(question).replace("\n", " ⏎ "))
res = retrieve(question)
for key in ("active", "superseded"):
    print(f"\n{key.upper()}")
    for i, c in enumerate(res[key], 1):
        print(f"  [{i}] {c['score']:.3f}  {c['doc_title'][:42]} | {c['label'] or '-'} | p.{c['page']}")
        print("       " + c["content"][:230].replace("\n", " "))
