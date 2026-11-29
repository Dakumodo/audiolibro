"""Rutas de datos y parámetros globales."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = "Audiolibro"
# Se incrementa cuando cambia la lógica de extracción: invalida los book.json cacheados.
EXTRACTOR_VERSION = 3

HOST = "127.0.0.1"
DEFAULT_PORT = 8765

TTS_CONCURRENCY = 3
TTS_RETRIES = 3
TTS_PREFETCH = 3  # informativo para el cliente
VOICES_CACHE_HOURS = 24
DEFAULT_VOICE = "es-MX-DaliaNeural"
PARAGRAPH_GAP_MS = 400


def data_dir() -> Path:
    override = os.environ.get("AUDIOLIBRO_DATA")
    if override:
        base = Path(override)
    else:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / APP_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def books_dir() -> Path:
    p = data_dir() / "books"
    p.mkdir(parents=True, exist_ok=True)
    return p


def audio_cache_dir() -> Path:
    p = data_dir() / "audio"
    p.mkdir(parents=True, exist_ok=True)
    return p


def exports_dir() -> Path:
    p = data_dir() / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def static_dir() -> Path:
    return Path(__file__).parent / "static"
