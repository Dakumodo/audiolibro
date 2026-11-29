"""Modelo de datos del libro procesado."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

BlockType = Literal["paragraph", "heading", "image", "caption"]


class SentenceSpan(BaseModel):
    start: int
    end: int


class SourceRef(BaseModel):
    page: Optional[int] = None  # PDF: índice de página (0-based)
    bbox: Optional[list[float]] = None  # PDF: x0, y0, x1, y1 en puntos
    href: Optional[str] = None  # EPUB: archivo del spine
    anchor: Optional[str] = None  # EPUB: id del elemento


class Block(BaseModel):
    id: str
    type: BlockType
    text: str = ""
    sentences: list[SentenceSpan] = Field(default_factory=list)
    skipped: bool = False
    image: Optional[str] = None  # nombre de archivo en images/
    link: Optional[str] = None  # id del bloque al que apunta (entradas del índice impreso)
    source: SourceRef = Field(default_factory=SourceRef)

    @property
    def speakable(self) -> bool:
        return self.type in ("paragraph", "heading", "caption") and not self.skipped and bool(self.text.strip())


class Chapter(BaseModel):
    id: str
    title: str
    level: int = 1
    skipped: bool = False
    blocks: list[Block] = Field(default_factory=list)


class Book(BaseModel):
    id: str
    title: str
    author: str = ""
    language: str = ""
    format: Literal["pdf", "epub"]
    cover: Optional[str] = None
    page_count: int = 0
    page_sizes: list[list[float]] = Field(default_factory=list)  # PDF: [ancho, alto] por página
    extractor_version: int = 0
    warnings: list[str] = Field(default_factory=list)
    chapters: list[Chapter] = Field(default_factory=list)

    def iter_blocks(self):
        for ch in self.chapters:
            for b in ch.blocks:
                yield ch, b

    def find_block(self, block_id: str) -> Optional[Block]:
        for _, b in self.iter_blocks():
            if b.id == block_id:
                return b
        return None

    def find_chapter(self, chapter_id: str) -> Optional[Chapter]:
        return next((c for c in self.chapters if c.id == chapter_id), None)


class BookSummary(BaseModel):
    id: str
    title: str
    author: str
    format: str
    cover: Optional[str]
    language: str
    chapters: int
    added_at: float
    progress_pct: float = 0.0
