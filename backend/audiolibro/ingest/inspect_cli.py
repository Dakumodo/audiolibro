"""`audiolibro inspect`: vuelca estructura y descartes para revisar la limpieza a ojo."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from . import extract


def inspect_file(path: str, full: bool = False) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception:
        pass
    src = Path(path)
    with tempfile.TemporaryDirectory() as tmp:
        book, report = extract(src, Path(tmp), "inspect")
        print(f"Título : {book.title}")
        print(f"Autor  : {book.author or '-'}")
        print(f"Idioma : {book.language or '?'}   Formato: {book.format}   Páginas: {book.page_count or '-'}")
        for w in book.warnings:
            print(f"AVISO  : {w}")
        print()
        removed = getattr(report, "removed", {})
        if removed:
            print("== Descartado ==")
            for kind, items in removed.items():
                if isinstance(items, list):
                    print(f"  {kind}: {len(items)}")
                    for it in items[:6]:
                        print(f"     · {it}")
                    if len(items) > 6:
                        print(f"     … y {len(items) - 6} más")
                else:
                    print(f"  {kind}: {items}")
            print()
        print(f"Imágenes: {getattr(report, 'images', 0)}  Figuras vectoriales: {getattr(report, 'figures', 0)}  "
              f"Índice del libro usado: {'sí' if getattr(report, 'used_toc', False) else 'no'}")
        print()
        print("== Capítulos ==")
        total_chars = 0
        for ch in book.chapters:
            texts = [b for b in ch.blocks if b.type != "image" and not b.skipped]
            chars = sum(len(b.text) for b in texts)
            total_chars += 0 if ch.skipped else chars
            mark = " [OMITIDO]" if ch.skipped else ""
            imgs = sum(1 for b in ch.blocks if b.type == "image")
            print(f"{'  ' * (ch.level - 1)}[{ch.id}] {ch.title}{mark}  — {len(texts)} bloques, {chars} car., {imgs} img")
            show = texts if full or len(texts) <= 4 else [*texts[:2], None, *texts[-2:]]
            for b in show:
                if b is None:
                    print("        …")
                    continue
                t = b.text if full else (b.text[:140] + ("…" if len(b.text) > 140 else ""))
                print(f"        {b.type[:4]:4} │ {t}")
        minutes = total_chars / 15 / 60  # ~15 caracteres por segundo hablado
        print()
        dur = f"{minutes / 60:.1f} h" if minutes >= 60 else f"{max(1, round(minutes))} min"
        print(f"Texto a leer: {total_chars:,} caracteres ≈ {dur} de audio")
