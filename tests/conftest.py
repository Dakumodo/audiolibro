"""Fixtures: libros sintéticos con todo lo que la limpieza debe eliminar."""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest
from ebooklib import epub

W, H = 420, 595
BODY = 11
LEFT, RIGHT = 50, 370
LEAD = 14


def _logo_png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.set_rect(pix.irect, (200, 30, 30))
    return pix.tobytes("png")


def _photo_png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 200), False)
    pix.set_rect(pix.irect, (30, 120, 200))
    pix.set_rect(pymupdf.IRect(50, 50, 150, 150), (240, 220, 40))
    return pix.tobytes("png")


def _lines(page: pymupdf.Page, y: float, lines: list[str], indent: bool = True, size: float = BODY) -> float:
    for i, text in enumerate(lines):
        x = LEFT + (16 if indent and i == 0 else 0)
        page.insert_text((x, y), text, fontsize=size, fontname="helv")
        y += LEAD
    return y + 2


def _furniture(page: pymupdf.Page, n: int, logo: bytes) -> None:
    page.insert_text((LEFT, 32), "El libro de prueba", fontsize=8, fontname="helv")
    page.insert_text((W / 2 - 5, 570), str(n), fontsize=9, fontname="helv")
    page.insert_image(pymupdf.Rect(W - 40, 15, W - 25, 30), stream=logo)


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    doc = pymupdf.open()
    logo = _logo_png()

    # 1: portada / créditos
    p = doc.new_page(width=W, height=H)
    p.insert_text((LEFT, 200), "EL LIBRO DE PRUEBA", fontsize=24, fontname="hebo")
    p.insert_text((LEFT, 240), "Autora Ejemplo", fontsize=14, fontname="helv")
    p.insert_text((LEFT, 500), "© 2024 Editorial Ficticia. ISBN 978-0-00-000000-0", fontsize=8, fontname="helv")

    # 2: capítulo 1
    p = doc.new_page(width=W, height=H)
    _furniture(p, 2, logo)
    p.insert_text((LEFT, 110), "Capítulo 1", fontsize=20, fontname="hebo")
    y = 150
    y = _lines(p, y, [
        "Era una mañana tranquila en el pueblo y nadie",
        "esperaba lo que estaba por ocurrir aquel día.",
    ])
    # párrafo con llamada a nota en superíndice
    p.insert_text((LEFT + 16, y), "La campana sonó tres veces", fontsize=BODY, fontname="helv")
    xw = LEFT + 16 + pymupdf.get_text_length("La campana sonó tres veces", "helv", BODY)
    p.insert_text((xw + 1, y - 4), "1", fontsize=6, fontname="helv")
    p.insert_text((xw + 6, y), " y todos salieron.", fontsize=BODY, fontname="helv")
    y += LEAD + 2
    y = _lines(p, y, [
        "Después vino un silencio largo, extraño y muy",
        "profundo que duró hasta bien entrada la conti-",
    ])
    # nota al pie con filete
    p.draw_line((LEFT, 515), (LEFT + 100, 515), width=0.5)
    p.insert_text((LEFT, 528), "1 Esta es una nota al pie que no se lee.", fontsize=8, fontname="helv")

    # 3: continuación + ilustración
    p = doc.new_page(width=W, height=H)
    _furniture(p, 3, logo)
    y = _lines(p, 80, [
        "nuación de la palabra cortada entre páginas.",
    ], indent=False)
    p.insert_image(pymupdf.Rect(LEFT, 120, RIGHT, 330), stream=_photo_png())
    _lines(p, 360, [
        "Debajo de la ilustración sigue el relato con",
        "normalidad hasta el final del capítulo.",
    ])

    # 4: capítulo 2
    p = doc.new_page(width=W, height=H)
    _furniture(p, 4, logo)
    p.insert_text((LEFT, 110), "Capítulo 2", fontsize=20, fontname="hebo")
    y = _lines(p, 150, [
        "El segundo capítulo comienza aquí con un",
        "párrafo breve.",
    ])
    _lines(p, y, [
        "Y termina con otro párrafo más.",
    ])

    doc.set_toc([[1, "Capítulo 1", 2], [1, "Capítulo 2", 4]])
    doc.set_metadata({"title": "El libro de prueba", "author": "Autora Ejemplo"})
    out = tmp_path / "prueba.pdf"
    doc.save(out)
    doc.close()
    return out


@pytest.fixture
def sample_pdf_no_toc(tmp_path: Path, sample_pdf: Path) -> Path:
    doc = pymupdf.open(sample_pdf)
    doc.set_toc([])
    out = tmp_path / "prueba_sin_toc.pdf"
    doc.save(out)
    doc.close()
    return out


XHTML = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops">
<head><title>{title}</title></head><body{body_attr}>{body}</body></html>"""


@pytest.fixture
def sample_epub(tmp_path: Path) -> Path:
    book = epub.EpubBook()
    book.set_identifier("prueba-123")
    book.set_title("Libro EPUB de prueba")
    book.set_language("es")
    book.add_author("Autor Ejemplo")
    book.set_cover("cover.png", _photo_png(), create_page=True)

    img = epub.EpubItem(uid="ilus", file_name="images/ilus.png", media_type="image/png", content=_photo_png())
    tiny = epub.EpubItem(uid="orn", file_name="images/orn.png", media_type="image/png", content=_logo_png())
    book.add_item(img)
    book.add_item(tiny)

    copyright_page = epub.EpubHtml(title="Créditos", file_name="copy.xhtml", lang="es")
    copyright_page.content = XHTML.format(
        title="Créditos", body_attr="",
        body='<section epub:type="copyright-page"><p>© 2024 Editorial. Todos los derechos reservados.</p></section>')

    c1 = epub.EpubHtml(title="Capítulo 1", file_name="c1.xhtml", lang="es")
    c1.content = XHTML.format(title="c1", body_attr="", body="""
<section epub:type="chapter">
<h1>Capítulo 1</h1>
<p><img src="images/orn.png" alt=""/></p>
<p>Primer párrafo del libro con una nota<a epub:type="noteref" href="#n1">1</a> en medio.</p>
<p>Segundo párrafo<span epub:type="pagebreak" id="pg5" title="5">5</span> sin número de página.</p>
<p>Tercer párrafo con llamada antigua<a href="notas.xhtml#n2"><sup>2</sup></a> al estilo Calibre.</p>
<figure><img src="images/ilus.png" alt="Un mapa"/><figcaption>Mapa del reino</figcaption></figure>
<div>Texto suelto en un div <em>con énfasis</em>.<p>Y un párrafo anidado.</p></div>
<aside epub:type="footnote" id="n1"><p>1. Esta nota no se debe leer.</p></aside>
</section>""")

    c2 = epub.EpubHtml(title="Capítulos 2 y 3", file_name="c2.xhtml", lang="es")
    c2.content = XHTML.format(title="c2", body_attr="", body="""
<h2 id="cap2">Capítulo 2</h2>
<p>Contenido del capítulo dos.</p>
<h2 id="cap3">Capítulo 3</h2>
<p>Contenido del capítulo tres.</p>""")

    notes = epub.EpubHtml(title="Notas", file_name="notas.xhtml", lang="es")
    notes.content = XHTML.format(title="Notas", body_attr="", body="<h1>Notas</h1><p id='n2'>2. Nota final.</p>")

    for it in (copyright_page, c1, c2, notes):
        book.add_item(it)
    book.toc = [
        epub.Link("c1.xhtml", "Capítulo 1", "c1"),
        epub.Link("c2.xhtml#cap2", "Capítulo 2", "c2"),
        epub.Link("c2.xhtml#cap3", "Capítulo 3", "c3"),
        epub.Link("notas.xhtml", "Notas", "notas"),
    ]
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["cover", copyright_page, "nav", c1, c2, notes]
    out = tmp_path / "prueba.epub"
    epub.write_epub(str(out), book)
    return out


@pytest.fixture(autouse=True)
def isolated_data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "data"
    monkeypatch.setenv("AUDIOLIBRO_DATA", str(d))
    return d
