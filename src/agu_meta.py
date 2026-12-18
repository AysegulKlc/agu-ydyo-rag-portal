"""AGU belgeleri için üst veri (metadata) çıkarma ve madde bazlı parçalama.

Saf Python: model, veritabanı veya PDF kütüphanesi gerektirmez, bu yüzden
tek başına test edilebilir.

- Dosya adından durum çıkarır: Active_ / Superseded_ / Untrusted_ önekleri.
- İsteğe bağlı manifest.csv (file,status,year,title) dosya adı çıkarımını ezer.
- 3 parçalama kipi: "madde" (yönetmelik), "section" (el kitabı 1.7 gibi
  başlıklar), "page" (başlık bulunamazsa sayfa bazlı).
"""

import csv
import re
from dataclasses import dataclass
from pathlib import Path

STATUS_PREFIXES = {
    "active": "ACTIVE",
    "superseded": "SUPERSEDED",
    "untrusted": "UNTRUSTED",
}


@dataclass
class DocInfo:
    file: str
    title: str
    year: int | None
    status: str  # ACTIVE | SUPERSEDED | UNTRUSTED | UNKNOWN


@dataclass
class RawChunk:
    label: str  # "Madde 13", "§1.7", "" (sayfa kipi)
    page: int  # parçanın başladığı sayfa (1'den)
    part: int  # uzun maddeler bölünürse 0, 1, 2...
    text: str


def _strip_extensions(name: str) -> str:
    """'X.pdf.pdf' / 'X.PDF.pdf' gibi tekrarlı uzantıları temizler."""
    return re.sub(r"(\.(pdf|txt|md))+$", "", name, flags=re.I)


def parse_filename(name: str) -> DocInfo:
    stem = _strip_extensions(Path(name).name)
    m = re.match(r"^(active|superseded|untrusted)[_\- ]+(.*)$", stem, re.I)
    if m:
        status = STATUS_PREFIXES[m.group(1).lower()]
        title = m.group(2)
    else:
        status = "UNTRUSTED" if "test_note" in stem.lower() else "UNKNOWN"
        title = stem
    title = re.sub(r"_+", " ", title).strip()
    ym = re.search(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)", stem)
    year = int(ym.group(1)) if ym else None
    return DocInfo(file=name, title=title, year=year, status=status)


def load_manifest(path: Path) -> dict[str, dict]:
    """manifest.csv: file,status,year,title (başlık satırı zorunlu)."""
    if not path.exists():
        return {}
    out = {}
    with path.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            out[row["file"].strip()] = row
    return out


def resolve_doc(name: str, manifest: dict[str, dict]) -> DocInfo:
    info = parse_filename(name)
    row = manifest.get(name)
    if row:
        if row.get("status"):
            info.status = row["status"].strip().upper()
        if row.get("year"):
            info.year = int(row["year"])
        if row.get("title"):
            info.title = row["title"].strip()
    return info


# Başlık örnekleri: "MADDE 13-", "Madde 11(1)", "M A D D E  2 –" (harf aralıklı
# PDF çıkarımı), "GEÇİCİ MADDE 1 -", "EK MADDE 2". Satır başı atıflar
# ("Madde 5 uyarınca") başlık sayılmaz.
MADDE_RE = re.compile(
    r"^\s*(?:(GEÇİCİ|GEÇICI|Geçici|EK|Ek)\s+)?(?:M\s?A\s?D\s?D\s?E|Madde)\s+(\d{1,3})\s*(?:$|[–—\-:.(])"
)
_SECTION_LINE = re.compile(r"^\s*(\d{1,2}(?:\.\d{1,2}){1,3})\.?\s+(\S.*)$")
_CAPS_TITLE = re.compile(r"^((?:[A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ0-9&/’'\-]*\s?)+)")


def madde_match(line: str) -> str | None:
    m = MADDE_RE.match(line)
    if not m:
        return None
    kind = m.group(1)
    prefix = "Geçici Madde " if kind and kind.upper().startswith("GEÇ") else (
        "Ek Madde " if kind else "Madde ")
    return f"{prefix}{m.group(2)}"


def section_match(line: str) -> str | None:
    """'1.7 DEVAMSIZLIK Derslere...' -> '§1.7 DEVAMSIZLIK'. Tablo satırlarını
    (rakamla başlayan kalan metin) ve çok uzun küçük harfli satırları reddeder."""
    m = _SECTION_LINE.match(line)
    if not m:
        return None
    num, rest = m.group(1), m.group(2).strip()
    if len(rest) < 3 or not rest[0].isalpha():
        return None
    caps = _CAPS_TITLE.match(rest)
    caps_title = caps.group(1).strip() if caps and len(caps.group(1).strip()) >= 4 else ""
    if len(rest) > 80 and not caps_title:
        return None
    title = caps_title or rest
    return f"§{num} {title[:50]}".strip()


def detect_mode(pages: list[str]) -> str:
    lines = [ln for p in pages for ln in p.splitlines()]
    if sum(1 for ln in lines if madde_match(ln)) >= 3:
        return "madde"
    if sum(1 for ln in lines if section_match(ln)) >= 3:
        return "section"
    return "page"


def split_long(text: str, max_chars: int, overlap: int) -> list[str]:
    text = text.strip()
    if not text:
        return []
    if len(text) <= max_chars:
        return [text]
    out, start = [], 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        if end < len(text):
            cut = text.rfind("\n", start + max_chars // 2, end)
            if cut == -1:
                cut = text.rfind(" ", start + max_chars // 2, end)
            if cut != -1:
                end = cut
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        nxt = max(end - overlap, start + 1)
        nl = text.find("\n", nxt, end)  # örtüşme satırı ortadan kesmesin
        if nl != -1:
            nxt = nl + 1
        start = nxt
    return [p for p in out if p]


def _is_article_title(line: str) -> bool:
    """Türkçe mevzuatta 'MADDE N-' satırından hemen önce gelen madde başlığını
    tanır (örn. 'Devam zorunluluğu', '(Değişik:SK-...) Sağlık raporları...')."""
    s = line.strip()
    if not (3 <= len(s) <= 95):
        return False
    if madde_match(s) or " : " in s:
        return False
    if s[-1] in ".;:?!\"”":
        return False
    if re.match(r"^(?:\(\d+\)|[a-zçğıöşü]\)|\d+\.)", s):
        return False
    return s[0].isalpha() or s.startswith(("(Değişik", "(Ek"))


def chunk_document(
    pages: list[str], max_chars: int = 1000, overlap: int = 100
) -> tuple[str, list[RawChunk]]:
    """Sayfa metinlerini parçalar (liste[0] = sayfa 1). Döner: (kip, parçalar).
    Bir madde sayfa sınırını geçerse sayfa başına ayrı parça üretilir; her parçanın
    sayfa numarası tam ve doğrudur."""
    mode = detect_mode(pages)
    chunks: list[RawChunk] = []

    if mode == "page":
        for i, page_text in enumerate(pages, start=1):
            for j, piece in enumerate(split_long(page_text, max_chars, overlap)):
                chunks.append(RawChunk("", i, j, piece))
        return mode, chunks

    matcher = madde_match if mode == "madde" else section_match
    label: str = "Giriş"
    buf: list[tuple[int, str]] = []  # (sayfa, satır)

    def flush():
        """Bir madde sayfa sınırını geçerse sayfa başına ayrı parça üretir:
        böylece her parçanın sayfa numarası tam ve doğrudur (atıf doğrulaması
        için tek sayfa = tek atıf)."""
        if not buf:
            return
        part = 0
        i = 0
        while i < len(buf):
            pg = buf[i][0]
            j = i
            while j < len(buf) and buf[j][0] == pg:
                j += 1
            segment = "\n".join(line for _, line in buf[i:j])
            for piece in split_long(segment, max_chars, overlap):
                chunks.append(RawChunk(label, pg, part, piece))
                part += 1
            i = j

    for page_no, page_text in enumerate(pages, start=1):
        for line in page_text.splitlines():
            new_label = matcher(line)
            if new_label:
                carried: list[tuple[int, str]] = []
                if mode == "madde":
                    while buf and not buf[-1][1].strip():
                        buf.pop()
                    if buf and buf[-1][0] == page_no and _is_article_title(buf[-1][1]):
                        carried.append(buf.pop())
                flush()
                label, buf = new_label, carried + [(page_no, line)]
            else:
                buf.append((page_no, line))
    flush()
    return mode, chunks


TABLE_HINTS = ("takvim", "tatiller_listesi")  # yalnızca takvim ve tatil listeleri
TABLE_CHUNK_CHARS = 450  # takvimde küçük parçalar: ~5 satır, tek olay = tek anlam
TEXT_CHUNK_CHARS = 1000


def is_table_doc(name: str) -> bool:
    return any(h in name.lower() for h in TABLE_HINTS)


def chunk_params(name: str, text_chars: int = TEXT_CHUNK_CHARS) -> tuple[int, int]:
    """(max_chars, overlap): takvimlerde satır bazlı, örtüşmesiz küçük parçalar."""
    return (TABLE_CHUNK_CHARS, 0) if is_table_doc(name) else (text_chars, 100)


def table_to_text(table: list[list]) -> str:
    """pdfplumber tablosunu 'hücre | hücre | hücre' satırlarına çevirir. Böylece
    takvimlerde etkinlik adı ile tarihi AYNI satırda kalır (düz metin çıkarımı
    sütunları karıştırıp tarihi yanlış etkinliğe bitiştirebiliyor)."""
    rows = []
    for row in table:
        cells = [" ".join((c or "").split()) for c in row]
        cells = [c for c in cells if c]
        if cells:
            rows.append(" | ".join(cells))
    return "\n".join(rows)
