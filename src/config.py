"""Merkezi konfigürasyon — AGU YDYO Regulation & SOP Decision Portal.

Foundry Local model alias'ları, model önbellek dizini, SQLite veritabanı yolu
ve kalibre edilmiş benzerlik eşiği tek noktadan buradan yönetilir.
"""

from pathlib import Path

# --- Proje kök dizini ---
BASE_DIR = Path(__file__).resolve().parent.parent

# --- Foundry Local SDK ayarları ---
APP_NAME = "mc_rag"
MODEL_CACHE_DIR = str(BASE_DIR / "foundry_local_data" / "model_cache")

# Model catalog alias'ları -> manager.catalog.get_model(alias)
EMBEDDING_MODEL_ALIAS = "qwen3-embedding-0.6b"
CHAT_MODEL_ALIAS = "phi-3.5-mini"

# --- Retrieval benzerlik eşiği (agu_calibrate.py ile kalibre edildi) ---
# İlgili AGU sorguları >= 0.558, kapsam dışı sorgular <= 0.341 -> güvenli orta nokta 0.45.
MIN_SCORE_THRESHOLD = 0.45

# --- Depolama ---
DB_PATH = BASE_DIR / "db" / "rag.db"
