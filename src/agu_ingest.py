"""AGU PDF'lerini madde bazlı parçalayıp (üst veriyle) SQLite'a yazar.

Klasör: data/agu_pdfs/   (isteğe bağlı manifest.csv: file,status,year,title)
Dosya adı Active_ / Superseded_ / Untrusted_ ile başlamalı (ya da manifest).

Önce parçalamayı GÖZLE KONTROL edin (embedding/model gerekmez):
    python -m src.agu_ingest --inspect
Sonra gerçek yazma:
    python -m src.agu_ingest
"""

import argparse
import importlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from src.agu_meta import (
    chunk_document,
    chunk_params,
    is_table_doc,
    load_manifest,
    resolve_doc,
    table_to_text,
)

logging.getLogger("pdfminer").setLevel(logging.ERROR)  # "FontBBox" gürültüsünü sustur

PDF_DIR = Path("data/agu_pdfs")
PREVIEW = Path("data/agu_chunks_preview.jsonl")
BATCH = 32
MAX_CHARS = int(os.getenv("AGU_CHUNK_CHARS", "1000"))  # düz metin; takvimler chunk_params ile 450
MIN_PAGE_CHARS = 20  # bu eşiğin altındaki görüntülü sayfalar OCR ile okunur

_WINRT_OCR_SCRIPT = r"""
param([string[]]$ImgPaths)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]
function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$lang = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]::new('tr')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if (-not $engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
$results = foreach ($imgPath in $ImgPaths) {
    $fs = [System.IO.File]::OpenRead($imgPath)
    $ras = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($fs)
    try {
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($ras)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $res = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $items = foreach ($line in $res.Lines) {
            $ws = @($line.Words)
            if ($ws.Count -eq 0) { continue }
            $x0 = ($ws | ForEach-Object { $_.BoundingRect.X } | Measure-Object -Minimum).Minimum
            $y0 = ($ws | ForEach-Object { $_.BoundingRect.Y } | Measure-Object -Minimum).Minimum
            $x1 = ($ws | ForEach-Object { $_.BoundingRect.X + $_.BoundingRect.Width } | Measure-Object -Maximum).Maximum
            $y1 = ($ws | ForEach-Object { $_.BoundingRect.Y + $_.BoundingRect.Height } | Measure-Object -Maximum).Maximum
            [PSCustomObject]@{ text = $line.Text; x0 = $x0; y0 = $y0; x1 = $x1; y1 = $y1 }
        }
        [PSCustomObject]@{ items = @($items) }
    } finally {
        $ras.Dispose()
        $fs.Dispose()
    }
}
ConvertTo-Json -InputObject @($results) -Depth 5 -Compress
"""


_OCR_FIXES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"\bResnü\s+Tdd\s*\|\s*Tarh\s*\|\s*TatdGrtbd\b"), "Resmi Tatil | Tarih | Tatil Günleri | Tatil Süresi"),
    (re.compile(r"\bYılbaş\b"), "Yılbaşı"),
    (re.compile(r"\bRarnazan\b"), "Ramazan"),
    (re.compile(r"\bBayramıl\b|\bBayrarnı\b"), "Bayramı"),
    (re.compile(r"\bCumhuriyet\s+Bayram\b(?!ı)"), "Cumhuriyet Bayramı"),
    (re.compile(r"\bDemokrası\b"), "Demokrasi"),
    (re.compile(r"\bGüru\b"), "Günü"),
    (re.compile(r"\bCurna\b"), "Cuma"),
    (re.compile(r"\bı\s+(Ocak|Şubat|Mart|Nisan|Mayıs|Haziran|Temmuz|Ağustos|Eylül|Ekim|Kasım|Aralık)\b"), r"1 \1"),
    (re.compile(r"\bı\s+(?:Gün|Cün)\b"), "1 Gün"),
    (re.compile(r"\b(\d+)\s+Cün\b"), r"\1 Gün"),
    (re.compile(r"Atatürk'ü\s+Anma\.\s*"), "Atatürk'ü Anma, "),
]


def _normalize_ocr_text(text: str) -> str:
    """Windows OCR'ın düşük çözünürlüklü Türkçe tablolarda ürettiği tipik harf
    kaymalarını (ı->1, rn->m, Cün->Gün) temizler."""
    for pat, rep in _OCR_FIXES:
        text = pat.sub(rep, text)
    return text


def _layout_ocr_items(items: list[dict], is_table: bool = False) -> str:
    """OCR satır kutularını Y koordinatına göre satırlara gruplar.
    Tablo belgelerinde aynı satırdaki hücreler ' | ' ile birleştirilir."""
    if not items:
        return ""
    ordered = sorted(items, key=lambda it: ((it["y0"] + it["y1"]) / 2.0, it["x0"]))
    rows: list[list[dict]] = []
    for it in ordered:
        yc = (it["y0"] + it["y1"]) / 2.0
        h = max(it["y1"] - it["y0"], 1.0)
        if rows:
            ry = sum((x["y0"] + x["y1"]) / 2.0 for x in rows[-1]) / len(rows[-1])
            rh = sum(max(x["y1"] - x["y0"], 1.0) for x in rows[-1]) / len(rows[-1])
            if abs(yc - ry) <= max(h, rh) * 0.6:
                rows[-1].append(it)
                continue
        rows.append([it])
    sep = " | " if is_table else " "
    out = []
    for row in rows:
        row.sort(key=lambda x: x["x0"])
        line = sep.join(str(x["text"]).strip() for x in row if str(x.get("text", "")).strip())
        if line:
            out.append(_normalize_ocr_text(line))
    return "\n".join(out)


def _ocr_images_winrt(image_paths: list[Path], is_table: bool = False) -> list[str]:
    """Windows yerleşik OCR motoru (Windows.Media.Ocr, Türkçe destekli)."""
    if sys.platform != "win32" or not image_paths:
        return []
    with tempfile.TemporaryDirectory() as td:
        ps1 = Path(td) / "winrt_ocr.ps1"
        ps1.write_text(_WINRT_OCR_SCRIPT, encoding="utf-8")
        cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(ps1), *[str(p) for p in image_paths],
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=120)
        if proc.returncode != 0 or not proc.stdout.strip():
            return []
        try:
            payload = json.loads(proc.stdout.strip())
        except json.JSONDecodeError:
            return []
        if isinstance(payload, dict):
            payload = [payload]
        return [_layout_ocr_items(entry.get("items") or [], is_table=is_table) for entry in payload]


def _ocr_images_tesseract(image_paths: list[Path]) -> list[str]:
    """Tesseract yedek OCR yolu (pytesseract + tesseract kuruluysa)."""
    if not image_paths or not shutil.which("tesseract"):
        return []
    try:
        pytesseract = importlib.import_module("pytesseract")
        from PIL import Image
    except ImportError:
        return []
    out = []
    for img_path in image_paths:
        with Image.open(img_path) as img:
            try:
                text = pytesseract.image_to_string(img, lang="tur+eng")
            except Exception:
                text = pytesseract.image_to_string(img)
        out.append(text.strip())
    return out


def ocr_pdf_pages(
    path: Path, page_indices: list[int], is_table: bool = False, scale: float = 2.5
) -> dict[int, str]:
    """Metinsiz/taranmış PDF sayfalarını görüntüye çevirip OCR ile okur."""
    if not page_indices:
        return {}
    try:
        import pypdfium2 as pdfium
    except ImportError:
        return {}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        img_paths: list[Path] = []
        valid_indices: list[int] = []
        pdf = pdfium.PdfDocument(str(path))
        try:
            for idx in page_indices:
                if 0 <= idx < len(pdf):
                    img_path = tmp / f"page_{idx}.png"
                    pdf[idx].render(scale=scale).to_pil().save(img_path)
                    img_paths.append(img_path)
                    valid_indices.append(idx)
        finally:
            pdf.close()
        if not img_paths:
            return {}
        texts = _ocr_images_winrt(img_paths, is_table=is_table)
        if not any(t.strip() for t in texts):
            texts = _ocr_images_tesseract(img_paths)
        return {
            idx: text
            for idx, text in zip(valid_indices, texts)
            if text and text.strip()
        }


def read_pdf_pages(path: Path) -> list[str]:
    """pypdfium2 öncelikli: eski PDF'lerde pypdf Türkçe karakterleri parçalıyor
    ("sa ğ ladı ğ ınız"), pdfium temiz çıkarıyor. Yoksa pypdf'e düşer."""
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        try:
            return [
                pdf[i].get_textpage().get_text_range().replace("\r\n", "\n").replace("\r", "\n")
                for i in range(len(pdf))
            ]
        finally:
            pdf.close()
    except ImportError:
        from pypdf import PdfReader

        return [(p.extract_text() or "") for p in PdfReader(str(path)).pages]


def read_document_pages(path: Path) -> list[str]:
    """Sayfa metinleri. Takvim ve tatil listelerinde tablo satırları korunur
    (etkinlik | başlangıç | bitiş); metinsiz/taranmış sayfalara OCR uygulanır."""
    pages = read_pdf_pages(path)
    table_doc = is_table_doc(path.name)
    image_pages: set[int] | None = None
    try:
        import pdfplumber
    except ImportError:
        pdfplumber = None

    if pdfplumber is not None:
        with pdfplumber.open(str(path)) as pdf:
            image_pages = {i for i, pg in enumerate(pdf.pages) if pg.images}
            if table_doc:
                for i, pg in enumerate(pdf.pages):
                    text = "\n".join(table_to_text(tb) for tb in pg.extract_tables())
                    if text.count("\n") >= 4:  # en az 5 satır: gerçek bir tablo
                        pages[i] = text

    empty_idxs = [i for i, p in enumerate(pages) if len(p.strip()) < MIN_PAGE_CHARS]
    if empty_idxs:
        if image_pages is not None:
            ocr_idxs = [i for i in empty_idxs if i in image_pages]
        else:
            ocr_idxs = empty_idxs
        if ocr_idxs:
            ocr_texts = ocr_pdf_pages(path, ocr_idxs, is_table=table_doc)
            for idx, txt in ocr_texts.items():
                pages[idx] = txt
    return pages


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=str(PDF_DIR))
    ap.add_argument("--inspect", action="store_true",
                    help="Yalnızca parçala ve özet/önizleme yaz (embedding yok).")
    ap.add_argument("--file", default=None,
                    help="Yalnızca belirli bir PDF dosya adını indeksle (diğerlerini atla).")
    args = ap.parse_args()

    pdf_dir = Path(args.dir)
    manifest = load_manifest(pdf_dir / "manifest.csv")
    conn = embed_client = agu_store_mod = None
    if not args.inspect:
        from src import agu_store as agu_store_mod
        from src.foundry_client import get_embedding_client
        conn = agu_store_mod.connect()
        embed_client = get_embedding_client()

    preview_rows = []
    for path in sorted(pdf_dir.glob("*.pdf")):
        if args.file and path.name != args.file:
            continue
        doc = resolve_doc(path.name, manifest)
        if doc.status == "UNKNOWN":
            print(f"ATLANDI (durum belirsiz, ad öneki/manifest yok): {path.name}")
            continue
        pages = read_document_pages(path)
        n_chars = sum(len(p) for p in pages)
        if n_chars < 200 * max(len(pages), 1) * 0.1:
            print(f"UYARI: {path.name} neredeyse metinsiz (taranmış PDF olabilir, OCR gerekir)")
        max_chars, overlap = chunk_params(path.name, MAX_CHARS)
        mode, chunks = chunk_document(pages, max_chars, overlap)
        short = sum(1 for c in chunks if len(c.text) < 80)
        labels = [c.label or f"p.{c.page}" for c in chunks]
        print(f"{path.name}\n   durum={doc.status} yıl={doc.year} kip={mode} "
              f"parça={len(chunks)} kısa(<80)={short}\n   ilk etiketler: {labels[:12]}")

        for c in chunks:
            preview_rows.append({
                "file": doc.file,
                "title": doc.title,
                "status": doc.status,
                "year": doc.year,
                "label": c.label,
                "page": c.page,
                "part": c.part,
                "text": c.text,
            })
        if args.inspect or not chunks or embed_client is None or agu_store_mod is None or conn is None:
            continue

        texts = [f"{doc.title} | {c.label}\n{c.text}" for c in chunks]
        vectors = []
        for i in range(0, len(texts), BATCH):
            resp = embed_client.generate_embeddings(texts[i:i + BATCH])
            vectors += [np.asarray(it.embedding, dtype=np.float32) for it in resp.data]
        agu_store_mod.replace_document(conn, doc, chunks, vectors)
        print(f"   {len(chunks)} parça yazıldı")

    PREVIEW.parent.mkdir(parents=True, exist_ok=True)
    with PREVIEW.open("w", encoding="utf-8") as f:
        for r in preview_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\nÖnizleme: {PREVIEW}")
    if conn:
        conn.close()


if __name__ == "__main__":
    main()
