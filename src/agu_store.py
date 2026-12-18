"""AGU parçaları için SQLite depolama katmanı.

Tablo: agu_chunks. Veritabanı yolu src/config.py (DB_PATH) üzerinden yönetilir.
"""

import sqlite3

import numpy as np

from src import config

COLUMNS = (
    "id, doc_file, doc_title, year, status, label, page, part, content, embedding"
)


def connect() -> sqlite3.Connection:
    """DB dizinini oluşturur, SQLite bağlantısını açar ve agu_chunks şemasını kurar."""
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS agu_chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_file TEXT NOT NULL,
            doc_title TEXT NOT NULL,
            year INTEGER,
            status TEXT NOT NULL,
            label TEXT NOT NULL,
            page INTEGER NOT NULL,
            part INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding BLOB NOT NULL
        )
        """
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_agu_status ON agu_chunks(status)"
    )
    return conn


def replace_document(conn, doc, chunks, vectors) -> None:
    """doc: DocInfo, chunks: list[RawChunk], vectors: list[np.ndarray]."""
    conn.execute("DELETE FROM agu_chunks WHERE doc_file = ?", (doc.file,))
    conn.executemany(
        "INSERT INTO agu_chunks (doc_file, doc_title, year, status, label, page,"
        " part, content, embedding) VALUES (?,?,?,?,?,?,?,?,?)",
        [
            (
                doc.file, doc.title, doc.year, doc.status, c.label, c.page,
                c.part, c.text, v.astype(np.float32).tobytes(),
            )
            for c, v in zip(chunks, vectors)
        ],
    )
    conn.commit()


def fetch_by_status(conn, status: str):
    """Döner: (satırlar[dict], matris[np.ndarray]). Yoksa ([], boş)."""
    rows = conn.execute(
        f"SELECT {COLUMNS} FROM agu_chunks WHERE status = ?", (status,)
    ).fetchall()
    if not rows:
        return [], np.empty((0, 0), dtype=np.float32)
    keys = [k.strip() for k in COLUMNS.split(",")]
    dicts = [dict(zip(keys, r)) for r in rows]
    matrix = np.vstack([np.frombuffer(d.pop("embedding"), dtype=np.float32) for d in dicts])
    return dicts, matrix


def list_documents(conn) -> list[dict]:
    """İndekslenmiş belgelerin özet listesini (durum, yıl, başlık, parça sayısı) döner."""
    rows = conn.execute(
        """
        SELECT doc_file, doc_title, year, status,
               COUNT(*) AS chunk_count,
               MIN(page) AS min_page,
               MAX(page) AS max_page
        FROM agu_chunks
        GROUP BY doc_file, doc_title, year, status
        ORDER BY CASE status WHEN 'ACTIVE' THEN 0 WHEN 'SUPERSEDED' THEN 1 ELSE 2 END,
                 COALESCE(year, 9999) DESC,
                 doc_title ASC
        """
    ).fetchall()
    keys = ("doc_file", "doc_title", "year", "status", "chunk_count", "min_page", "max_page")
    return [dict(zip(keys, r)) for r in rows]
