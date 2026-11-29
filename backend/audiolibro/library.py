"""Gestión de libros importados: extracción, caché, overrides y render de páginas."""
from __future__ import annotations

import json
import shutil
import threading
from pathlib import Path

from .config import EXTRACTOR_VERSION, books_dir
from .db import get_db
from .ingest import detect_format, extract, file_id
from .models import Book

_cache: dict[str, Book] = {}
_lock = threading.Lock()


def book_dir(book_id: str) -> Path:
    return books_dir() / book_id


def source_path(book_id: str) -> Path | None:
    d = book_dir(book_id)
    for ext in ("pdf", "epub"):
        p = d / f"source.{ext}"
        if p.exists():
            return p
    return None


def import_file(tmp_path: Path, original_name: str) -> Book:
    """Importa un archivo ya guardado en disco. Devuelve el libro procesado."""
    fmt = detect_format(tmp_path)
    bid = file_id(tmp_path)
    d = book_dir(bid)
    d.mkdir(parents=True, exist_ok=True)
    src = d / f"source.{fmt}"
    if not src.exists():
        shutil.copyfile(tmp_path, src)
    try:
        book = _load_base(bid, force=False)
    except Exception:
        if not get_db().book_exists(bid):
            shutil.rmtree(d, ignore_errors=True)
        raise
    if book.title == src.stem and original_name and not load_overrides(bid).get("title"):
        # sin título en los metadatos: usamos el nombre del archivo original, no "source"
        return update_overrides(bid, {"title": Path(original_name).stem})
    get_db().upsert_book(book, original_name)
    with _lock:
        _cache.pop(bid, None)
    return get_book(bid)


def _load_base(book_id: str, force: bool) -> Book:
    d = book_dir(book_id)
    cached = d / "book.json"
    if cached.exists() and not force:
        try:
            book = Book.model_validate_json(cached.read_text(encoding="utf-8"))
            if book.extractor_version == EXTRACTOR_VERSION:
                return book
        except Exception:
            pass
    src = source_path(book_id)
    if src is None:
        raise FileNotFoundError(book_id)
    shutil.rmtree(d / "images", ignore_errors=True)
    book, _report = extract(src, d, book_id)
    cached.write_text(book.model_dump_json(), encoding="utf-8")
    return book


def _overrides_path(book_id: str) -> Path:
    return book_dir(book_id) / "overrides.json"


def load_overrides(book_id: str) -> dict:
    p = _overrides_path(book_id)
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _apply_overrides(book: Book, ov: dict) -> Book:
    chs = ov.get("chapters", {})
    blks = ov.get("blocks", {})
    for ch in book.chapters:
        o = chs.get(ch.id)
        if o:
            if o.get("title"):
                ch.title = o["title"]
            if "skipped" in o:
                ch.skipped = bool(o["skipped"])
        for b in ch.blocks:
            ob = blks.get(b.id)
            if ob and "skipped" in ob:
                b.skipped = bool(ob["skipped"])
    if ov.get("title"):
        book.title = ov["title"]
    return book


def get_book(book_id: str) -> Book:
    with _lock:
        if book_id in _cache:
            return _cache[book_id]
    base = _load_base(book_id, force=False)
    book = _apply_overrides(base, load_overrides(book_id))
    with _lock:
        _cache[book_id] = book
    return book


def update_overrides(book_id: str, patch: dict) -> Book:
    """patch = {chapters: {id: {title?, skipped?}}, blocks: {id: {skipped?}}, title?}"""
    ov = load_overrides(book_id)
    for key in ("chapters", "blocks"):
        for item_id, vals in (patch.get(key) or {}).items():
            ov.setdefault(key, {}).setdefault(item_id, {}).update(vals)
    if patch.get("title"):
        ov["title"] = patch["title"]
    _overrides_path(book_id).write_text(json.dumps(ov, ensure_ascii=False, indent=1), encoding="utf-8")
    with _lock:
        _cache.pop(book_id, None)
    book = get_book(book_id)
    get_db().upsert_book(book, "")
    return book


def reextract(book_id: str) -> Book:
    _load_base(book_id, force=True)
    with _lock:
        _cache.pop(book_id, None)
    return get_book(book_id)


def delete_book(book_id: str) -> None:
    with _lock:
        _cache.pop(book_id, None)
    shutil.rmtree(book_dir(book_id), ignore_errors=True)
    get_db().delete_book(book_id)


def render_page(book_id: str, page: int, zoom: float = 1.5) -> Path:
    """Renderiza una página de un PDF a PNG (cacheado en disco)."""
    import pymupdf

    src = source_path(book_id)
    if src is None or src.suffix != ".pdf":
        raise FileNotFoundError("Solo disponible para PDF")
    out_dir = book_dir(book_id) / "pages"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"p{page + 1:04d}_{int(zoom * 100)}.png"
    if not out.exists():
        with pymupdf.open(src) as doc:
            if not 0 <= page < len(doc):
                raise IndexError(page)
            pix = doc[page].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom))
            pix.save(str(out))
    return out


def speakable_ids(book: Book) -> list[str]:
    return [b.id for ch in book.chapters if not ch.skipped for b in ch.blocks if b.speakable]


def progress_pct(book: Book, block_id: str) -> float:
    ids = speakable_ids(book)
    if not ids or block_id not in ids:
        return 0.0
    return round(100 * ids.index(block_id) / len(ids), 1)
