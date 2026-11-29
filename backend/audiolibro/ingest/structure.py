"""Construcción de capítulos y marcado de secciones que no son contenido."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from ..models import Block, Chapter, SourceRef
from .sentences import split_sentences

CHAPTER_RE = re.compile(
    r"^\s*(cap[ií]tulo|chapter|parte|part|libro|book|pr[oó]logo|prologue|ep[ií]logo|epilogue|"
    r"introducci[oó]n|introduction|pref[aá]cio|prefacio|preface|pr[eé]face|interludio|ap[eé]ndice|appendix)\b",
    re.I,
)
SKIP_TITLE_RE = re.compile(
    r"^\s*(([ií]ndice|index)(\s+(general|anal[ií]tico|onom[aá]stico|alfab[eé]tico|tem[aá]tico))?|"
    r"contenidos?|contents|table of contents|tabla de contenidos?|sumario|"
    r"bibliograf[ií]a|bibliography|referencias( bibliogr[aá]ficas)?|references|works cited|"
    r"notas|notes|endnotes|notas finales|otros t[ií]tulos|also by|del mismo autor|copyright|cr[eé]ditos|credits|legal|"
    r"acerca de (esta edici[oó]n|este libro)|about the publisher)\s*$",
    re.I,
)
FRONT_MATTER_RE = re.compile(
    r"(©|\bISBN\b|todos los derechos|all rights reserved|dep[oó]sito legal|impreso en|printed in|"
    r"primera edici[oó]n|first published|queda rigurosamente prohibida)",
    re.I,
)


@dataclass
class RawBlock:
    """Bloque intermedio antes de asignarlo a un capítulo."""
    type: str  # paragraph | heading | image | caption
    text: str = ""
    page: Optional[int] = None
    bbox: Optional[list[float]] = None
    size: float = 0.0
    image: Optional[str] = None
    href: Optional[str] = None
    anchor: Optional[str] = None
    skipped: bool = False
    meta: dict = field(default_factory=dict)


@dataclass
class ChapterSeed:
    title: str
    level: int = 1
    skipped: bool = False
    blocks: list[RawBlock] = field(default_factory=list)


def title_should_skip(title: str) -> bool:
    return bool(SKIP_TITLE_RE.match(title.strip().rstrip(".:")))


def looks_like_front_matter(blocks: list[RawBlock]) -> bool:
    text = " ".join(b.text for b in blocks if b.type != "image")
    return bool(FRONT_MATTER_RE.search(text))


def looks_like_toc(blocks: list[RawBlock]) -> bool:
    """Página de índice impresa: muchas líneas que terminan en número de página."""
    texts = [b.text for b in blocks if b.type in ("paragraph", "heading") and b.text]
    if len(texts) < 4:
        return False
    hits = sum(1 for t in texts if re.search(r"(\.{3,}|…|\s)\s*\d{1,4}\s*$", t) and len(t) < 160)
    return hits / len(texts) > 0.6


TOC_LINE_RE = re.compile(r"(_{3,}|\.{4,}|…{2,}|(\s\.){3,}|-{4,})\s*\d{1,4}\s*$")


def is_toc_line(text: str) -> bool:
    """Entrada de un índice impreso: «CAPÍTULO 1 ______ 12» o «Prólogo ....... 7»."""
    return len(text) < 250 and bool(TOC_LINE_RE.search(text))


def finalize(seeds: list[ChapterSeed]) -> list[Chapter]:
    """Convierte semillas en capítulos con ids estables y frases segmentadas."""
    chapters: list[Chapter] = []
    made: dict[int, Block] = {}
    pending: list[tuple[Block, RawBlock]] = []
    for seed in seeds:
        if not any(b.text.strip() or b.image for b in seed.blocks):
            continue
        skipped = seed.skipped or title_should_skip(seed.title) or looks_like_toc(seed.blocks)
        ci = len(chapters) + 1
        ch = Chapter(id=f"c{ci:03d}", title=seed.title.strip() or f"Sección {ci}", level=seed.level,
                     skipped=skipped)
        for bi, rb in enumerate(seed.blocks, start=1):
            text = rb.text.strip()
            blk = Block(
                id=f"{ch.id}-b{bi:04d}",
                type=rb.type,  # type: ignore[arg-type]
                text=text,
                sentences=split_sentences(text) if rb.type != "image" else [],
                skipped=rb.skipped or (rb.type != "image" and is_toc_line(text)),
                image=rb.image,
                source=SourceRef(page=rb.page, bbox=rb.bbox, href=rb.href, anchor=rb.anchor),
            )
            ch.blocks.append(blk)
            made[id(rb)] = blk
            if rb.meta.get("link_target") is not None:
                pending.append((blk, rb.meta["link_target"]))
        chapters.append(ch)
    for blk, target in pending:
        dest = made.get(id(target))
        if dest is not None and dest is not blk:
            blk.link = dest.id
    _link_toc_by_title(chapters)
    return chapters


def _norm(t: str) -> str:
    return re.sub(r"[^\w]+", "", t.lower())


def _link_toc_by_title(chapters: list[Chapter]) -> None:
    """Enlaza entradas de índice sin vínculo comparando con los títulos de capítulo."""
    targets = [(_norm(c.title), c) for c in chapters if c.blocks]
    for ch in chapters:
        for b in ch.blocks:
            if b.link or b.type == "image" or not is_toc_line(b.text):
                continue
            entry = _norm(TOC_LINE_RE.sub("", b.text))
            if len(entry) < 3:
                continue
            for norm, target in targets:
                if target is ch or len(norm) < 3:
                    continue
                if entry == norm or entry.startswith(norm) or norm.startswith(entry):
                    first = next((x for x in target.blocks if x.type != "image"), target.blocks[0])
                    b.link = first.id
                    break


def short_title(text: str, limit: int = 80) -> str:
    t = re.sub(r"\s+", " ", text).strip()
    return t if len(t) <= limit else t[: limit - 1].rstrip() + "…"
