"""Punto de entrada de la ingesta: detecta el formato y produce un Book."""
from __future__ import annotations

import hashlib
from pathlib import Path

from ..models import Book
from .language import detect_language


def file_id(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:20]


def detect_format(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(8)
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK"):
        return "epub"
    ext = path.suffix.lower().lstrip(".")
    if ext in ("pdf", "epub"):
        return ext
    raise ValueError("Formato no soportado: solo se aceptan archivos EPUB o PDF.")


def extract(path: Path, book_dir: Path, book_id: str) -> tuple[Book, object]:
    fmt = detect_format(path)
    book_dir.mkdir(parents=True, exist_ok=True)
    if fmt == "pdf":
        from .pdf import extract_pdf
        book, report = extract_pdf(path, book_dir, book_id)
    else:
        from .epub import extract_epub
        book, report = extract_epub(path, book_dir, book_id)
    if not book.language:
        sample = " ".join(b.text for _, b in book.iter_blocks() if b.type == "paragraph")
        book.language = detect_language(sample)
    from ..config import EXTRACTOR_VERSION
    book.extractor_version = EXTRACTOR_VERSION
    if not any(b.speakable for _, b in book.iter_blocks()):
        book.warnings.append("No se encontró texto legible en el libro.")
    return book, report
