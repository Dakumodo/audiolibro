"""Extracción de libros EPUB (2 y 3) con ebooklib + BeautifulSoup."""
from __future__ import annotations

import posixpath
import re
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

import ebooklib
from bs4 import BeautifulSoup, Comment, NavigableString, Tag, XMLParsedAsHTMLWarning
from ebooklib import epub

from ..models import Book
from .common import collapse
from .structure import ChapterSeed, RawBlock, finalize, looks_like_front_matter, short_title

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = {
    "p", "div", "section", "article", "ul", "ol", "li", "blockquote", "table", "thead", "tbody", "tfoot",
    "tr", "td", "th", "figure", "figcaption", "caption", "dl", "dt", "dd", "pre", "hr", "aside", "header",
    "footer", "main", "hgroup", "center", "address", "body", "details", "summary",
}
DROP_TAGS = {"script", "style", "nav", "head", "title", "noscript", "template", "audio", "video", "object", "iframe", "math"}
NOTE_TYPES = {"footnote", "endnote", "rearnote", "note", "footnotes", "endnotes", "rearnotes"}
SKIP_DOC_TYPES = {"cover", "toc", "copyright-page", "landmarks", "index", "bibliography", "endnotes",
                  "footnotes", "rearnotes", "loi", "lot", "page-list", "colophon"}
SKIP_GUIDE_TYPES = {"cover", "toc", "copyright-page", "index", "bibliography", "colophon"}
NOTE_REF_TEXT = re.compile(r"^\s*(\[\s*\d{1,3}\s*\]|\(\s*\d{1,3}\s*\)|\d{1,3}|[*†‡§¶]+)\s*$")
MIN_IMAGE_PX = 120


@dataclass
class EpubReport:
    removed: dict[str, int] = field(default_factory=dict)
    images: int = 0
    used_toc: bool = False

    def count(self, key: str, n: int = 1) -> None:
        self.removed[key] = self.removed.get(key, 0) + n


def _etypes(tag: Tag) -> set[str]:
    raw = " ".join(filter(None, [tag.get("epub:type"), tag.get("role")]))
    raw = raw.replace("doc-", "")
    return set(raw.lower().split())


def _flatten_toc(toc, level: int = 1, out: list | None = None) -> list[tuple[int, str, str, str]]:
    """[(nivel, título, href_sin_fragmento, fragmento)]"""
    out = [] if out is None else out
    for entry in toc:
        if isinstance(entry, tuple) and len(entry) == 2:
            section, children = entry
            href = getattr(section, "href", "") or ""
            if href:
                out.append((level, section.title or "", *_split_href(href)))
            _flatten_toc(children, level + 1, out)
        elif isinstance(entry, (epub.Link, epub.Section)):
            href = getattr(entry, "href", "") or ""
            if href:
                out.append((level, entry.title or "", *_split_href(href)))
        elif isinstance(entry, list):
            _flatten_toc(entry, level, out)
    return out


def _split_href(href: str) -> tuple[str, str]:
    href = unquote(href)
    path, _, frag = href.partition("#")
    return posixpath.normpath(path) if path else "", frag


class _Walker:
    def __init__(self, book: epub.EpubBook, href: str, img_dir: Path, report: EpubReport,
                 blocks: list[RawBlock], frags: set[str], doc_skip: bool, saved_images: dict[str, str]):
        self.book = book
        self.href = href
        self.img_dir = img_dir
        self.report = report
        self.blocks = blocks
        self.frags = frags
        self.found: dict[str, int] = {}
        self.doc_skip = doc_skip
        self.saved = saved_images
        self.first_heading: str | None = None
        self.pending_link: str | None = None

    # ------------------------------------------------------------------ limpieza previa
    def preclean(self, soup: BeautifulSoup) -> None:
        for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
            c.extract()
        for t in soup.find_all(list(DROP_TAGS)):
            t.decompose()
        for t in soup.find_all(True):
            if t.decomposed:
                continue
            types = _etypes(t)
            style = (t.get("style") or "").replace(" ", "").lower()
            if (
                types & NOTE_TYPES
                or "noteref" in types
                or "pagebreak" in types
                or t.has_attr("hidden")
                or "display:none" in style
            ):
                self.report.count("notas/marcas de página")
                t.decompose()
                continue
            if t.name in ("a", "sup") and NOTE_REF_TEXT.match(t.get_text()):
                href = t.get("href") or (t.find("a").get("href") if t.find("a") else "") or ""
                if t.name == "sup" or "#" in href:
                    self.report.count("llamadas a nota")
                    t.decompose()

    # ------------------------------------------------------------------ recorrido
    def walk_doc(self, soup: BeautifulSoup) -> None:
        body = soup.body or soup
        self._check_anchor(body)
        self._walk(body, "paragraph")

    def _check_anchor(self, tag: Tag) -> None:
        tid = tag.get("id")
        if tid and tid in self.frags and tid not in self.found:
            self.found[tid] = len(self.blocks)

    def _anchors_inside(self, tag: Tag) -> None:
        self._check_anchor(tag)
        for d in tag.find_all(id=True):
            self._check_anchor(d)

    def _emit(self, kind: str, text: str, anchor: str | None = None) -> None:
        text = collapse(text)
        if not text or not re.search(r"\w", text):
            return
        if kind == "heading" and self.first_heading is None:
            self.first_heading = text
        meta: dict = {"doc_skip": self.doc_skip}
        if self.pending_link:
            meta["href_link"] = self.pending_link
        self.pending_link = None
        self.blocks.append(RawBlock(kind, text=text, href=self.href, anchor=anchor, skipped=self.doc_skip,
                                    meta=meta))

    def _walk(self, el: Tag, kind: str) -> None:
        buf: list[str] = []
        anchor = el.get("id")

        def flush():
            nonlocal buf
            if buf:
                self._emit(kind, "".join(buf), anchor)
                buf = []

        for child in list(el.children):
            if isinstance(child, NavigableString):
                buf.append(str(child))
                continue
            if not isinstance(child, Tag):
                continue
            name = (child.name or "").lower().split(":")[-1]
            if name in ("img", "image", "svg"):
                flush()
                self._check_anchor(child)
                self._image(child)
                continue
            if name == "br":
                buf.append(" ")
                continue
            if name in HEADINGS:
                flush()
                self._check_anchor(child)
                self._walk(child, "heading")
                continue
            if name in BLOCKS or child.find(list(BLOCKS | HEADINGS)):
                flush()
                self._check_anchor(child)
                sub = "caption" if name in ("figcaption", "caption") else ("heading" if kind == "heading" else "paragraph")
                self._walk(child, sub)
                continue
            # contenido en línea: un ancla aquí apunta al párrafo que se está armando
            self._anchors_inside(child)
            a = child if name == "a" else child.find("a")
            if a is not None and a.get("href") and not self.pending_link:
                target = a["href"]
                if not re.match(r"^[a-z]+:", target):
                    path, _, frag = unquote(target).partition("#")
                    path = posixpath.normpath(posixpath.join(posixpath.dirname(self.href), path)) if path else self.href
                    self.pending_link = f"{path}#{frag}"
            imgs = child.find_all(["img", "image"])
            buf.append(child.get_text())
            if imgs:
                flush()
                for im in imgs:
                    self._image(im)
        flush()

    # ------------------------------------------------------------------ imágenes
    def _image(self, tag: Tag) -> None:
        if tag.name and tag.name.lower().endswith("svg"):
            inner = tag.find(lambda t: t.name and t.name.lower().split(":")[-1] == "image")
            if inner is None:
                return
            tag = inner
        src = tag.get("src") or tag.get("xlink:href") or tag.get("href")
        if not src or src.startswith("data:"):
            return
        path = posixpath.normpath(posixpath.join(posixpath.dirname(self.href), unquote(src.split("#")[0])))
        name = self.saved.get(path)
        if name is None:
            item = self.book.get_item_with_href(path)
            if item is None:
                return
            data = item.get_content()
            if not _big_enough(data, path):
                self.saved[path] = ""
                return
            ext = posixpath.splitext(path)[1].lower() or ".img"
            name = f"img{len([v for v in self.saved.values() if v]) + 1:04d}{ext}"
            (self.img_dir / name).write_bytes(data)
            self.saved[path] = name
            self.report.images += 1
        if name:
            self.blocks.append(RawBlock("image", text=collapse(tag.get("alt") or ""), image=name, href=self.href,
                                        skipped=False, meta={"doc_skip": self.doc_skip}))


def _big_enough(data: bytes, path: str) -> bool:
    if path.lower().endswith(".svg"):
        return True
    try:
        import pymupdf
        pix = pymupdf.Pixmap(data)
        return pix.width >= MIN_IMAGE_PX and pix.height >= MIN_IMAGE_PX
    except Exception:
        return len(data) > 8_000


def _meta(book: epub.EpubBook, name: str) -> str:
    vals = book.get_metadata("DC", name)
    return collapse(vals[0][0]) if vals and vals[0] and vals[0][0] else ""


def _save_cover(book: epub.EpubBook, book_dir: Path) -> str | None:
    item = None
    covers = list(book.get_items_of_type(ebooklib.ITEM_COVER))
    if covers:
        item = covers[0]
    else:
        meta = book.get_metadata("OPF", "cover")
        if meta:
            cid = meta[0][1].get("content")
            item = book.get_item_with_id(cid) if cid else None
    if item is None:
        imgs = [i for i in book.get_items_of_type(ebooklib.ITEM_IMAGE) if "cover" in (i.get_name() or "").lower()]
        item = imgs[0] if imgs else None
    if item is None:
        return None
    ext = posixpath.splitext(item.get_name())[1].lower() or ".jpg"
    name = f"cover{ext}"
    (book_dir / name).write_bytes(item.get_content())
    return name


def extract_epub(path: Path, book_dir: Path, book_id: str) -> tuple[Book, EpubReport]:
    report = EpubReport()
    img_dir = book_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        book = epub.read_epub(str(path), options={"ignore_ncx": False})

    toc = [t for t in _flatten_toc(book.toc) if t[2]]
    report.used_toc = len(toc) >= 2
    frags_by_href: dict[str, set[str]] = {}
    for _, _, href, frag in toc:
        if frag:
            frags_by_href.setdefault(href, set()).add(frag)

    guide_skip = {
        _split_href(g.get("href", ""))[0]
        for g in (book.guide or [])
        if (g.get("type") or "").lower() in SKIP_GUIDE_TYPES
    }

    blocks: list[RawBlock] = []
    doc_start: dict[str, int] = {}
    frag_pos: dict[tuple[str, str], int] = {}
    doc_titles: list[tuple[int, str]] = []
    saved_images: dict[str, str] = {}

    for idref, linear in book.spine:
        item = book.get_item_with_id(idref)
        if item is None or item.get_type() != ebooklib.ITEM_DOCUMENT:
            continue
        href = posixpath.normpath(item.get_name())
        if isinstance(item, epub.EpubNav):
            continue
        raw_html = item.content if isinstance(item.content, (bytes, str)) and item.content else item.get_content()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(raw_html, "lxml")
        body = soup.body
        doc_types: set[str] = set()
        if body is not None:
            doc_types |= _etypes(body)
            for sec in body.find_all(["section", "div"], recursive=False):
                doc_types |= _etypes(sec)
        doc_skip = (linear == "no") or href in guide_skip or bool(doc_types & SKIP_DOC_TYPES)
        if doc_skip:
            report.count("documentos omitidos (portada/índice/créditos)")
        walker = _Walker(book, href, img_dir, report, blocks, frags_by_href.get(href, set()), doc_skip, saved_images)
        walker.preclean(soup)
        doc_start[href] = len(blocks)
        walker.walk_doc(soup)
        for frag, pos in walker.found.items():
            frag_pos[(href, frag)] = pos
        doc_titles.append((doc_start[href], walker.first_heading or ""))

    # ---- vínculos internos (índices dentro del libro)
    for b in blocks:
        ref = b.meta.pop("href_link", None)
        if not ref:
            continue
        path, _, frag = ref.partition("#")
        pos = frag_pos.get((path, frag)) if frag else None
        if pos is None and frag:
            pos = next((i for i, x in enumerate(blocks) if x.href == path and x.anchor == frag), None)
        if pos is None:
            pos = doc_start.get(path)
        if pos is not None and pos < len(blocks) and blocks[pos] is not b:
            b.meta["link_target"] = blocks[pos]

    # ---- capítulos
    seeds: list[ChapterSeed] = []
    starts: list[tuple[int, int, str]] = []
    if report.used_toc:
        seen: set[int] = set()
        for lvl, title, href, frag in toc:
            pos = frag_pos.get((href, frag)) if frag else None
            if pos is None:
                pos = doc_start.get(href)
            if pos is None:
                continue
            if pos in seen:
                # mismo punto de inicio (p. ej. "Parte I" + "Capítulo 1"): conserva el más específico
                starts = [s for s in starts if s[0] != pos]
            seen.add(pos)
            starts.append((pos, min(lvl, 3), title))
        starts.sort(key=lambda s: s[0])
    if len(starts) < 2:
        starts = [(pos, 1, title) for pos, title in doc_titles]
        report.used_toc = False

    starts = [s for s in starts if s[0] < len(blocks)]
    if starts and starts[0][0] > 0:
        pre = blocks[: starts[0][0]]
        skip_pre = all(b.meta.get("doc_skip") or b.type == "image" for b in pre) or looks_like_front_matter(pre)
        seeds.append(ChapterSeed("Inicio", 1, skip_pre, pre))
    for n, (pos, lvl, title) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(blocks)
        chunk = blocks[pos:end]
        if not title:
            first_head = next((b.text for b in chunk if b.type == "heading"), "")
            title = first_head or f"Sección {n + 1}"
        skipped = bool(chunk) and all(b.meta.get("doc_skip") for b in chunk)
        seeds.append(ChapterSeed(short_title(title), lvl, skipped, chunk))
    if not starts and blocks:
        seeds.append(ChapterSeed("Libro", 1, False, blocks))

    cover = _save_cover(book, book_dir)
    language = (_meta(book, "language") or "").split("-")[0].lower()
    result = Book(
        id=book_id,
        title=_meta(book, "title") or path.stem,
        author=_meta(book, "creator"),
        language=language,
        format="epub",
        cover=cover,
        chapters=finalize(seeds),
    )
    return result, report
