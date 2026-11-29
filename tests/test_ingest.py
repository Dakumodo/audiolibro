from pathlib import Path

from audiolibro.ingest import extract
from audiolibro.ingest.common import is_page_number, join_lines, normalize
from audiolibro.ingest.sentences import split_sentences


def _all_text(book, include_skipped=False):
    return " ".join(
        b.text for ch in book.chapters if include_skipped or not ch.skipped
        for b in ch.blocks if include_skipped or not b.skipped
    )


# ----------------------------------------------------------------- utilidades

def test_normalize_ligatures_and_spaces():
    assert normalize("eﬃcaz   y­bien") == "efficaz ybien"


def test_join_lines_dehyphenates():
    assert join_lines(["la conti-", "nuación"]) == "la continuación"
    assert join_lines(["franco-", "Alemán"]) == "franco- Alemán"


def test_page_numbers():
    for t in ("12", "- 12 -", "Página 7", "xiv", "Page 3 of 10"):
        assert is_page_number(t), t
    assert not is_page_number("Capítulo 1")


def test_sentences():
    t = "El Sr. Pérez llegó. ¿Vino solo? «Sí», dijo J. R. Tolkien."
    parts = [t[s.start:s.end] for s in split_sentences(t)]
    assert parts == ["El Sr. Pérez llegó.", "¿Vino solo?", "«Sí», dijo J. R. Tolkien."]


# ----------------------------------------------------------------- PDF

def test_pdf_cleaning(sample_pdf: Path, tmp_path: Path):
    book, report = extract(sample_pdf, tmp_path / "b", "id1")
    text = _all_text(book)
    assert "El libro de prueba" not in text  # encabezado
    assert "nota al pie" not in text  # nota al pie
    assert "tres veces y todos salieron" in text  # superíndice eliminado
    assert "continuación de la palabra cortada" in text  # guion entre páginas
    assert "ISBN" not in text  # créditos omitidos
    for _, b in book.iter_blocks():
        assert b.text.strip() not in {"2", "3", "4"}
    assert report.used_toc


def test_pdf_chapters_and_paragraphs(sample_pdf: Path, tmp_path: Path):
    book, _ = extract(sample_pdf, tmp_path / "b", "id1")
    titles = [c.title for c in book.chapters if not c.skipped]
    assert titles == ["Capítulo 1", "Capítulo 2"]
    c1 = book.chapters[1]
    paras = [b.text for b in c1.blocks if b.type == "paragraph"]
    assert paras[0].startswith("Era una mañana")
    assert paras[1].startswith("La campana")
    assert paras[2].startswith("Después vino")
    assert c1.blocks[0].type == "heading"


def test_pdf_images(sample_pdf: Path, tmp_path: Path):
    book, report = extract(sample_pdf, tmp_path / "b", "id1")
    imgs = [b for _, b in book.iter_blocks() if b.type == "image"]
    assert len(imgs) == 1  # el logo repetido se descarta
    assert (tmp_path / "b" / "images" / imgs[0].image).exists()
    assert imgs[0].source.page == 2


def test_pdf_without_toc_uses_headings(sample_pdf_no_toc: Path, tmp_path: Path):
    book, report = extract(sample_pdf_no_toc, tmp_path / "b", "id2")
    assert not report.used_toc
    titles = [c.title for c in book.chapters if not c.skipped]
    assert titles == ["Capítulo 1", "Capítulo 2"]


# ----------------------------------------------------------------- EPUB

def test_epub_cleaning(sample_epub: Path, tmp_path: Path):
    book, _ = extract(sample_epub, tmp_path / "e", "id3")
    text = _all_text(book)
    assert "nota en medio" in text and "nota1" not in text
    assert "no se debe leer" not in text
    assert "párrafo sin número" in text
    assert "antigua al estilo" in text
    assert "Todos los derechos" not in text
    assert "Nota final" not in text  # capítulo "Notas" omitido
    assert book.title == "Libro EPUB de prueba"
    assert book.language == "es"
    assert book.cover


def test_epub_chapters_split_by_fragment(sample_epub: Path, tmp_path: Path):
    book, _ = extract(sample_epub, tmp_path / "e", "id3")
    titles = [c.title for c in book.chapters if not c.skipped]
    assert titles == ["Capítulo 1", "Capítulo 2", "Capítulo 3"]
    c3 = [c for c in book.chapters if c.title == "Capítulo 3"][0]
    assert [b.text for b in c3.blocks] == ["Capítulo 3", "Contenido del capítulo tres."]


def test_epub_images_and_mixed_div(sample_epub: Path, tmp_path: Path):
    book, _ = extract(sample_epub, tmp_path / "e", "id3")
    c1 = [c for c in book.chapters if c.title == "Capítulo 1"][0]
    kinds = [b.type for b in c1.blocks]
    assert kinds.count("image") == 1  # el adorno diminuto se descarta
    assert "caption" in kinds
    texts = [b.text for b in c1.blocks]
    assert "Texto suelto en un div con énfasis." in texts
    assert "Y un párrafo anidado." in texts


def test_printed_toc_lines_are_skipped():
    from audiolibro.ingest.structure import is_toc_line
    assert is_toc_line("CAPÍTULO 2: CHICOS, LO SIENTO ______________________ 55")
    assert is_toc_line("Prólogo ............ 7")
    assert not is_toc_line("Y entonces dijo que eran las 12.")


def test_pdf_printed_toc_links(tmp_path: Path):
    import pymupdf
    doc = pymupdf.open()
    toc = doc.new_page(width=420, height=595)
    toc.insert_text((50, 100), "ÍNDICE", fontsize=11)
    toc.insert_text((50, 140), "CAPÍTULO 1: EL INICIO ________ 2", fontsize=11)
    toc.insert_text((50, 180), "CAPÍTULO 2: EL FINAL ________ 4", fontsize=11)
    doc.new_page(width=420, height=595)  # ilustración / página en blanco antes del capítulo
    for n, title in ((1, "Capítulo 1: El inicio"), (2, "Capítulo 2: El final")):
        p = doc.new_page(width=420, height=595)
        p.insert_text((50, 100), title, fontsize=20)
        p.insert_text((50, 150), f"Texto del capítulo {n} con suficiente contenido.", fontsize=11)
    doc[0].insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(45, 128, 380, 145), "page": 1, "to": pymupdf.Point(0, 0)})
    out = tmp_path / "toc.pdf"
    doc.save(out)
    book, _ = extract(out, tmp_path / "b", "toc")
    by_id = {b.id: (c.title, b) for c in book.chapters for b in c.blocks}
    entries = [b for _, b in book.iter_blocks() if b.text.startswith("CAPÍTULO")]
    assert len(entries) == 2 and all(e.skipped for e in entries)
    # con vínculo del PDF (salta la página en blanco) y sin vínculo (por título)
    assert by_id[entries[0].link][0] == "Capítulo 1: El inicio"
    assert by_id[entries[1].link][0] == "Capítulo 2: El final"
