"""Heurísticas de limpieza para PDF: encabezados, pies, números de página, notas al pie."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field

from .common import fingerprint, is_page_number

HEADER_ZONE = 0.09  # fracción superior de la página
FOOTER_ZONE = 0.09  # fracción inferior de la página
FOOTNOTE_REGION = 0.45  # las notas solo se buscan en la mitad inferior
FOOTNOTE_SIZE_RATIO = 0.88
MIN_REPEATS = 3


@dataclass
class Line:
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    size: float
    bold: bool
    block: int
    kind: str = "body"  # body | header | footer | pagenum | footnote | figure
    col: int = 0
    extra: dict = field(default_factory=dict)

    @property
    def height(self) -> float:
        return max(1.0, self.y1 - self.y0)


def body_font_size(lines: list[Line]) -> float:
    counter: Counter[float] = Counter()
    for ln in lines:
        counter[round(ln.size * 2) / 2] += len(ln.text)
    if not counter:
        return 10.0
    return counter.most_common(1)[0][0]


def mark_running_lines(pages: list[list[Line]], page_heights: list[float], body: float) -> None:
    """Marca encabezados/pies repetidos y números de página en los márgenes."""
    zone_lines: list[tuple[Line, str]] = []
    for lines in pages:
        if not lines:
            continue
        h = page_heights[lines[0].page]
        for ln in lines:
            if ln.y1 <= h * HEADER_ZONE + 2:
                zone_lines.append((ln, "header"))
            elif ln.y0 >= h * (1 - FOOTER_ZONE) - 2:
                zone_lines.append((ln, "footer"))

    fp_pages: dict[tuple[str, str], set[int]] = defaultdict(set)
    for ln, zone in zone_lines:
        fp = fingerprint(ln.text)
        if len(fp.replace("#", "")) >= 3:
            fp_pages[(zone, fp)].add(ln.page)

    for ln, zone in zone_lines:
        if is_page_number(ln.text):
            ln.kind = "pagenum"
            continue
        fp = fingerprint(ln.text)
        repeated = len(fp_pages.get((zone, fp), ())) >= MIN_REPEATS
        # Los títulos de capítulo suelen ser grandes: no los confundimos con encabezados.
        if repeated and ln.size <= body * 1.15:
            ln.kind = zone

    # Números de página que no están en la franja exacta pero son la última/primera línea
    for lines in pages:
        body_lines = [ln for ln in lines if ln.kind == "body"]
        if not body_lines:
            continue
        h = page_heights[body_lines[0].page]
        for cand in (body_lines[0], body_lines[-1]):
            if is_page_number(cand.text) and (cand.y1 < h * 0.15 or cand.y0 > h * 0.85):
                cand.kind = "pagenum"


_NOTE_START = re.compile(r"^\s*(\d{1,3}|[*†‡§¶]+|\[\d+\]|\(\d+\))[\s.)\]]")


def mark_footnotes(pages: list[list[Line]], page_heights: list[float], body: float) -> None:
    """Marca como nota al pie el grupo de líneas pequeñas al final de la página."""
    for lines in pages:
        body_lines = [ln for ln in lines if ln.kind == "body"]
        if not body_lines:
            continue
        h = page_heights[body_lines[0].page]
        group: list[Line] = []
        for ln in sorted(body_lines, key=lambda l: l.y0, reverse=True):
            if ln.size < body * FOOTNOTE_SIZE_RATIO and ln.y0 > h * (1 - FOOTNOTE_REGION):
                group.append(ln)
            else:
                break
        if not group:
            continue
        top = group[-1]
        if any(_NOTE_START.match(g.text) for g in group) or top.extra.get("rule_above"):
            for g in group:
                g.kind = "footnote"


def assign_columns(lines: list[Line], page_width: float) -> None:
    """Detecta maquetación a dos columnas y asigna índice de columna."""
    if len(lines) < 8:
        return
    mid = page_width / 2
    left = [l for l in lines if l.x1 <= mid + 6]
    right = [l for l in lines if l.x0 >= mid - 6]
    if len(left) < 0.25 * len(lines) or len(right) < 0.25 * len(lines):
        return
    col_top = min(l.y0 for l in left + right)
    col_bottom = max(l.y1 for l in left + right)
    for l in lines:
        if l in right:
            l.col = 2
        elif l in left:
            l.col = 1
        else:  # ocupa todo el ancho
            l.col = 0 if l.y0 < col_top + 1 else 3 if l.y0 >= col_bottom - 1 else 0


def reading_order(lines: list[Line]) -> list[Line]:
    return sorted(lines, key=lambda l: (l.col, round(l.y0, 1), l.x0))
