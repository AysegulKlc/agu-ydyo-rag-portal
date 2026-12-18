import numpy as np
from src import agu_store, config
from src.agu_meta import DocInfo, RawChunk


def test_roundtrip_and_status_separation(tmp_path, monkeypatch):
    # Gerçek veritabanına yazmamak için geçici DB kullanılır
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "db" / "test.sqlite")
    conn = agu_store.connect()

    act = DocInfo("Active_2026.pdf", "2026 YDYO", 2026, "ACTIVE")
    sup = DocInfo("Superseded_2019.pdf", "2019 YDYO", 2019, "SUPERSEDED")
    bad = DocInfo("test_note.txt", "test_note", None, "UNTRUSTED")
    ch = [RawChunk("Madde 13", 9, 0, "iki iş günü")]
    agu_store.replace_document(conn, act, ch, [np.array([1, 0, 0, 0], dtype=np.float32)])
    agu_store.replace_document(conn, sup, [RawChunk("Madde 8", 7, 0, "beş iş günü")],
                               [np.array([0, 1, 0, 0], dtype=np.float32)])
    agu_store.replace_document(conn, bad, [RawChunk("Giriş", 1, 0, "30 iş günü")],
                               [np.array([0, 0, 1, 0], dtype=np.float32)])

    rows, m = agu_store.fetch_by_status(conn, "ACTIVE")
    assert [r["label"] for r in rows] == ["Madde 13"] and m.shape == (1, 4)
    assert rows[0]["year"] == 2026 and "embedding" not in rows[0]
    sup_rows, _ = agu_store.fetch_by_status(conn, "SUPERSEDED")
    assert [r["content"] for r in sup_rows] == ["beş iş günü"]
    # ACTIVE/SUPERSEDED sorgusu UNTRUSTED içeriğini asla döndürmez
    assert all("30 iş günü" not in r["content"] for r in rows + sup_rows)

    # idempotent: aynı belge tekrar yazılınca çiftlenmez
    agu_store.replace_document(conn, act, ch, [np.array([1, 0, 0, 0], dtype=np.float32)])
    rows, _ = agu_store.fetch_by_status(conn, "ACTIVE")
    assert len(rows) == 1
    # list_documents özet sorgusu ACTIVE'i önce sıralar ve parça sayısını döner
    docs = agu_store.list_documents(conn)
    assert docs[0]["status"] == "ACTIVE" and docs[0]["chunk_count"] == 1
    assert len(docs) == 3
    conn.close()
