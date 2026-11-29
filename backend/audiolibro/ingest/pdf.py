"""Extracción de libros PDF con PyMuPDF."""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

from ..models import Book
from .common import collapse, ends_sentence, join_fragments, normalize, starts_lower
from .pdf_clean import (
    Line,
    assign_columns,
    body_font_size,
    mark_footnotes,
    mark_running_lines,
    reading_order,
)
from .structure import (
    CHAPTER_RE,
    ChapterSeed,
    RawBlock,
    finalize,
    looks_like_front_matter,
    short_title,
)

TEXT_FLAGS = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES & ~pymupdf.TEXT_PRESERVE_LIGATURES
MIN_IMAGE_AREA = 0.04
IMAGE_DPI = 150
_REF_SPAN = re.compile(r"^[\d*†‡§¶,\s\[\]()]+$")


class ScannedPDFError(ValueError):
    pass


@dataclass
class PdfReport:
    """Resumen de lo descartado, útil para `audiolibro inspect`."""
    body_size: float = 0.0
    removed: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))
    images: int = 0
    figures: int = 0
    used_toc: bool = False


# --------------------------------------------------------------------------- líneas

def _page_lines(page: pymupdf.Page, pno: int) -> list[Line]:
    data = page.get_text("dict", flags=TEXT_FLAGS)
    out: list[Line] = []
    for bno, b in enumerate(data["blocks"]):
        if b.get("type") != 0:
            continue
        for l in b["lines"]:
            dx, dy = l.get("dir", (1, 0))
            if abs(dy) > 0.1 or dx < 0:  # texto girado: marcas de agua, lomos…
                continue
            spans = [s for s in l["spans"] if s["text"].strip()]
            if not spans:
                continue
            maxsize = max(s["size"] for s in spans)
            kept, sup_start = [], False
            for i, s in enumerate(spans):
                is_ref = _REF_SPAN.match(s["text"]) and (s["flags"] & 1 or s["size"] < maxsize * 0.75)
                if is_ref and len(spans) > 1:
                    if i == 0:
                        sup_start = True
                    continue
                kept.append(s)
            if not kept:
                continue
            text = normalize("".join(s["text"] for s in l["spans"] if s in kept or not s["text"].strip()))
            if not text:
                continue
            chars = sum(len(s["text"]) for s in kept) or 1
            size = sum(s["size"] * len(s["text"]) for s in kept) / chars
            alnum = [s for s in kept if re.search(r"\w", s["text"])]
            bold = bool(alnum) and all((s["flags"] & 16) or "bold" in s["font"].lower() for s in alnum)
            x0, y0, x1, y1 = l["bbox"]
            ln = Line(pno, x0, y0, x1, y1, text, size, bold, bno)
            if sup_start:
                ln.extra["sup_start"] = True
            out.append(ln)
    return out


def _horizontal_rules(drawings: list[dict]) -> list[tuple[float, float, float]]:
    rules = []
    for d in drawings:
        r = d.get("rect")
        if r and r.height < 2.5 and r.width > 30:
            rules.append((r.y0, r.x0, r.x1))
    return rules


# --------------------------------------------------------------------------- figuras

def _figure_regions(doc: pymupdf.Document, page: pymupdf.Page, pno: int, lines: list[Line],
                    drawings: list[dict], xref_pages: Counter, img_dir: Path, report: PdfReport) -> list[Line]:
    """Devuelve pseudo-líneas tipo imagen y marca como 'figure' el texto que cae dentro."""
    area_page = page.rect.width * page.rect.height
    page_chars = sum(len(l.text) for l in lines)
    rects: list[tuple[pymupdf.Rect, str]] = []

    for info in page.get_image_info(xrefs=True):
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if r.is_empty:
            continue
        frac = (r.width * r.height) / area_page
        if frac < MIN_IMAGE_AREA:
            continue
        if info.get("xref") and xref_pages[info["xref"]] >= 3:
            continue  # logos y adornos repetidos
        if frac > 0.85 and page_chars > 300:
            continue  # imagen de fondo con texto encima
        rects.append((r, "image"))

    try:
        clusters = page.cluster_drawings(drawings=drawings) if drawings else []
    except Exception:  # pragma: no cover - depende del PDF
        clusters = []
    for r in clusters:
        r = pymupdf.Rect(r) & page.rect
        if r.width < 40 or r.height < 40:
            continue
        frac = (r.width * r.height) / area_page
        if frac < 0.06 or frac > 0.9:
            continue
        inside = sum(len(l.text) for l in lines if _center_in(l, r))
        if inside > 400:
            continue  # recuadro con texto, no una ilustración
        if any((r & ir).get_area() > 0.5 * r.get_area() for ir, _ in rects):
            continue
        rects.append((r, "figure"))

    out: list[Line] = []
    for idx, (r, kind) in enumerate(sorted(rects, key=lambda t: (t[0].y0, t[0].x0))):
        name = f"p{pno + 1:04d}_{idx + 1}.jpg"
        try:
            pix = page.get_pixmap(clip=r, dpi=IMAGE_DPI)
            if pix.alpha:
                pix = pymupdf.Pixmap(pix, 0)
            pix.save(str(img_dir / name), jpg_quality=85)
        except Exception:
            continue
        for l in lines:
            if l.kind == "body" and _center_in(l, r):
                l.kind = "figure"
        if kind == "image":
            report.images += 1
        else:
            report.figures += 1
        out.append(Line(pno, r.x0, r.y0, r.x1, r.y1, "", 0, False, -1, kind="image", extra={"image": name}))
    return out


def _center_in(l: Line, r: pymupdf.Rect) -> bool:
    cx, cy = (l.x0 + l.x1) / 2, (l.y0 + l.y1) / 2
    return r.x0 <= cx <= r.x1 and r.y0 <= cy <= r.y1


# --------------------------------------------------------------------------- párrafos

@dataclass
class _Para:
    lines: list[Line]
    at_boundary: bool  # primer párrafo de la página/columna
    indented: bool

    @property
    def text(self) -> str:
        out = ""
        for l in self.lines:
            out = join_fragments(out, l.text) if out else l.text
        return collapse(out)


def _margins(lines: list[Line]) -> dict[int, tuple[float, float]]:
    by_col: dict[int, list[Line]] = defaultdict(list)
    for l in lines:
        by_col[l.col].append(l)
    res = {}
    for col, ls in by_col.items():
        lefts = Counter(round(l.x0) for l in ls)
        left = min(x for x, c in lefts.items() if c >= max(1, lefts.most_common(1)[0][1] * 0.3))
        rights = sorted(l.x1 for l in ls)
        right = rights[int(len(rights) * 0.9)] if rights else 0
        res[col] = (left, right)
    return res


def _page_paragraphs(ordered: list[Line], body: float) -> list[_Para | Line]:
    """Agrupa las líneas de una página en párrafos; las imágenes pasan tal cual."""
    text_lines = [l for l in ordered if l.kind == "body"]
    margins = _margins(text_lines) if text_lines else {}
    items: list[_Para | Line] = []
    cur: list[Line] = []
    first_in_col: set[int] = set()

    def flush():
        nonlocal cur
        if cur:
            left = margins.get(cur[0].col, (cur[0].x0, cur[0].x1))[0]
            boundary = cur[0].col not in first_in_col
            first_in_col.add(cur[0].col)
            items.append(_Para(cur, boundary, cur[0].x0 - left > body * 0.8))
            cur = []

    for ln in ordered:
        if ln.kind == "image":
            flush()
            items.append(ln)
            continue
        if ln.kind != "body":
            continue
        if not re.search(r"\w", ln.text):  # separadores tipo "* * *"
            flush()
            continue
        if cur:
            p = cur[-1]
            left, right = margins.get(ln.col, (ln.x0, ln.x1))
            gap = ln.y0 - p.y1
            new = (
                ln.col != p.col
                or ln.y0 < p.y0 - 1  # volvimos arriba (otra columna)
                or abs(ln.size - p.size) > body * 0.15
                or gap > max(p.height, ln.height) * 0.6
                or (ln.x0 - left > body * 0.8 and (p.x0 - left < body * 0.5 or ends_sentence(p.text)))
                or (p.x1 < right - body * 3 and ends_sentence(p.text))
                or (ln.bold != p.bold and (ln.bold and ln.size >= body))
            )
            if new:
                flush()
        cur.append(ln)
    flush()
    return items


def _classify(para: _Para, body: float) -> str:
    text = para.text
    size = statistics.fmean(l.size for l in para.lines)
    if size >= body * 1.2 and len(text) < 200:
        return "heading"
    if all(l.bold for l in para.lines) and len(text) < 120 and len(para.lines) <= 3 and not text.endswith("."):
        return "heading"
    return "paragraph"


# --------------------------------------------------------------------------- capítulos

def _norm_title(t: str) -> str:
    return re.sub(r"[^\w]+", "", t.lower())


def _chapters_from_toc(doc: pymupdf.Document, blocks: list[RawBlock]) -> list[ChapterSeed] | None:
    toc = [e for e in doc.get_toc(simple=True) if e[2] >= 1 and e[0] <= 2]
    if len(toc) < 2:
        return None
    starts: list[tuple[int, int, str, int]] = []  # (block_index, level, title, toc_order)
    by_page: dict[int, list[int]] = defaultdict(list)
    for i, b in enumerate(blocks):
        if b.page is not None:
            by_page[b.page].append(i)
    for order, (lvl, title, page1, *_) in enumerate(toc):
        page = page1 - 1
        nt = _norm_title(title)
        idx = None
        cands = by_page.get(page, [])
        for prefer_heading in (True, False):
            for i in cands:
                b = blocks[i]
                if prefer_heading and b.type != "heading":
                    continue
                nb = _norm_title(b.text)
                if len(nb) >= 3 and (nb in nt or nt in nb):
                    idx = i
                    break
            if idx is not None:
                break
        if idx is None:
            # primer bloque en esa página o posterior
            idx = next((i for i, b in enumerate(blocks) if b.page is not None and b.page >= page), None)
        if idx is not None:
            starts.append((idx, lvl, title, order))
    if len(starts) < 2:
        return None
    starts.sort(key=lambda s: (s[0], s[3]))
    seeds: list[ChapterSeed] = []
    if starts[0][0] > 0:
        pre = blocks[: starts[0][0]]
        seeds.append(ChapterSeed("Inicio", 1, looks_like_front_matter(pre) or _tiny(pre), pre))
    for n, (idx, lvl, title, _) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(blocks)
        seeds.append(ChapterSeed(short_title(title), lvl, False, blocks[idx:end]))
    return seeds


def _tiny(blocks: list[RawBlock]) -> bool:
    return sum(len(b.text) for b in blocks) < 400


def _chapters_from_headings(blocks: list[RawBlock], body: float, page_count: int) -> list[ChapterSeed]:
    heads = [i for i, b in enumerate(blocks) if b.type == "heading"]
    cands = [i for i in heads if CHAPTER_RE.match(blocks[i].text)]
    if len(cands) < 2:
        cands = [i for i in heads if blocks[i].size >= body * 1.5]
    if len(cands) < 2 and heads:
        top = max(blocks[i].size for i in heads)
        cands = [i for i in heads if blocks[i].size >= top * 0.95]
    # fusiona títulos consecutivos ("CAPÍTULO 1" + "El comienzo")
    merged: list[int] = []
    for i in cands:
        if merged and i == merged[-1] + 1 and blocks[merged[-1]].type == "heading":
            continue
        merged.append(i)
    if len(merged) >= 2:
        seeds: list[ChapterSeed] = []
        if merged[0] > 0:
            pre = blocks[: merged[0]]
            seeds.append(ChapterSeed("Inicio", 1, looks_like_front_matter(pre) or _tiny(pre), pre))
        for n, i in enumerate(merged):
            end = merged[n + 1] if n + 1 < len(merged) else len(blocks)
            title = blocks[i].text
            if i + 1 < end and blocks[i + 1].type == "heading" and len(title) < 30:
                title = f"{title}. {blocks[i + 1].text}"
            seeds.append(ChapterSeed(short_title(title), 1, False, blocks[i:end]))
        return seeds
    # último recurso: cortes cada N páginas
    step = 10
    seeds = []
    for start in range(0, max(page_count, 1), step):
        chunk = [b for b in blocks if b.page is not None and start <= b.page < start + step]
        if chunk:
            seeds.append(ChapterSeed(f"Páginas {start + 1}–{min(start + step, page_count)}", 1, False, chunk))
    return seeds


# --------------------------------------------------------------------------- vínculos

def _link_for(links: list[tuple[pymupdf.Rect, int]], bbox: list[float]) -> int | None:
    r = pymupdf.Rect(bbox)
    best, best_area = None, 0.0
    for rect, target in links:
        inter = rect & r
        area = inter.get_area() if not inter.is_empty else 0.0
        if area > best_area and area >= 0.3 * max(1.0, min(r.get_area(), rect.get_area())):
            best, best_area = target, area
    return best


def _resolve_links(raw: list[RawBlock]) -> None:
    """Convierte 'link_page' en el bloque destino: el primer título de esa página, o su primer bloque."""
    by_page: dict[int, list[RawBlock]] = defaultdict(list)
    for b in raw:
        if b.page is not None:
            by_page[b.page].append(b)
    pages = sorted(by_page)
    for b in raw:
        target_page = b.meta.pop("link_page", None)
        if target_page is None or target_page == b.page:
            continue
        has_text = any(x.type != "image" for x in by_page.get(target_page, []))
        near = [p for p in pages if p == target_page or (not has_text and target_page < p <= target_page + 3)]
        if not near:
            near = [p for p in pages if p >= target_page][:1]
        if not near:
            continue
        # el destino suele ser una ilustración o página en blanco antes del título: buscamos el título cerca
        dest = next((x for p in near for x in by_page[p] if x.type == "heading"), None)
        if dest is None:
            blocks = by_page[near[0]]
            dest = next((x for x in blocks if x.type != "image"), blocks[0])
        b.meta["link_target"] = dest


# --------------------------------------------------------------------------- principal

def extract_pdf(path: Path, book_dir: Path, book_id: str) -> tuple[Book, PdfReport]:
    report = PdfReport()
    img_dir = book_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open(path)
    try:
        if doc.needs_pass:
            raise ValueError("El PDF está protegido con contraseña.")
        meta = doc.metadata or {}
        heights = [p.rect.height for p in doc]
        widths = [p.rect.width for p in doc]

        # 1) líneas por página
        pages: list[list[Line]] = []
        drawings_by_page: list[list[dict]] = []
        for pno, page in enumerate(doc):
            lines = _page_lines(page, pno)
            try:
                drawings = page.get_drawings()
            except Exception:  # pragma: no cover
                drawings = []
            rules = _horizontal_rules(drawings)
            for ln in lines:
                if any(ln.y0 - 18 <= ry <= ln.y0 + 1 and rx0 <= ln.x1 and rx1 >= ln.x0 for ry, rx0, rx1 in rules):
                    ln.extra["rule_above"] = True
                if ln.extra.get("sup_start"):
                    ln.extra["rule_above"] = True
            pages.append(lines)
            drawings_by_page.append(drawings)

        text_pages = sum(1 for p in pages if sum(len(l.text) for l in p) > 40)
        if len(doc) and text_pages / len(doc) < 0.1:
            raise ScannedPDFError(
                "Este PDF parece escaneado (imágenes sin texto seleccionable). Esta versión no incluye OCR.")

        all_lines = [l for p in pages for l in p]
        body = body_font_size(all_lines)
        report.body_size = body

        # 2) limpieza
        mark_running_lines(pages, heights, body)
        mark_footnotes(pages, heights, body)

        # 3) figuras
        xref_pages: Counter = Counter()
        for page in doc:
            for x in {i["xref"] for i in page.get_image_info(xrefs=True) if i.get("xref")}:
                xref_pages[x] += 1
        for pno, page in enumerate(doc):
            imgs = _figure_regions(doc, page, pno, pages[pno], drawings_by_page[pno], xref_pages, img_dir, report)
            pages[pno].extend(imgs)

        for l in all_lines:
            if l.kind != "body":
                report.removed[l.kind].append(f"p{l.page + 1}: {l.text[:90]}")

        # vínculos internos (índice impreso con enlaces a capítulos)
        links_by_page: dict[int, list[tuple[pymupdf.Rect, int]]] = defaultdict(list)
        for pno, page in enumerate(doc):
            try:
                for lk in page.get_links():
                    if lk.get("kind") == pymupdf.LINK_GOTO and lk.get("page", -1) >= 0:
                        links_by_page[pno].append((pymupdf.Rect(lk["from"]), lk["page"]))
            except Exception:  # pragma: no cover
                pass

        # 4) párrafos en orden de lectura
        raw: list[RawBlock] = []
        last_para: RawBlock | None = None
        for pno, lines in enumerate(pages):
            assign_columns([l for l in lines if l.kind in ("body", "image")], widths[pno])
            ordered = reading_order([l for l in lines if l.kind in ("body", "image")])
            for item in _page_paragraphs(ordered, body):
                if isinstance(item, Line):
                    raw.append(RawBlock("image", page=pno, bbox=[item.x0, item.y0, item.x1, item.y1],
                                        image=item.extra["image"]))
                    continue
                kind = _classify(item, body)
                text = item.text
                if not text:
                    continue
                # continuación de un párrafo cortado por salto de página/columna
                if (kind == "paragraph" and item.at_boundary and last_para is not None
                        and last_para.type == "paragraph" and not ends_sentence(last_para.text)
                        and (starts_lower(text) or not item.indented)):
                    last_para.text = join_fragments(last_para.text, text)
                    continue
                first = item.lines[0]
                same = [l for l in item.lines if l.page == first.page]
                bbox = [min(l.x0 for l in same), min(l.y0 for l in same),
                        max(l.x1 for l in same), max(l.y1 for l in same)]
                size = statistics.fmean(l.size for l in item.lines)
                rb = RawBlock(kind, text=text, page=first.page, bbox=bbox, size=size)
                target = _link_for(links_by_page.get(first.page, []), bbox)
                if target is not None:
                    rb.meta["link_page"] = target
                raw.append(rb)
                last_para = rb if kind == "paragraph" else None

        _resolve_links(raw)

        # 5) capítulos
        seeds = _chapters_from_toc(doc, raw)
        report.used_toc = seeds is not None
        if seeds is None:
            seeds = _chapters_from_headings(raw, body, len(doc))

        # 6) portada
        cover = None
        try:
            pix = doc[0].get_pixmap(dpi=60)
            pix.save(str(book_dir / "cover.jpg"), jpg_quality=80)
            cover = "cover.jpg"
        except Exception:
            pass

        title = collapse(meta.get("title") or "") or path.stem
        book = Book(
            id=book_id,
            title=title,
            author=collapse(meta.get("author") or ""),
            language=(getattr(doc, "language", None) or "").split("-")[0].lower(),
            format="pdf",
            cover=cover,
            page_count=len(doc),
            page_sizes=[[w, h] for w, h in zip(widths, heights)],
            chapters=finalize(seeds),
        )
        return book, report
    finally:
        doc.close()
