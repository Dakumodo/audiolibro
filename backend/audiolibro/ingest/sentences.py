"""Segmentación en frases con offsets de caracteres (es/en)."""
from __future__ import annotations

import re

from ..models import SentenceSpan

_ABBREV = {
    # español
    "sr", "sra", "srta", "sres", "dr", "dra", "lic", "ing", "prof", "profa", "d", "dña", "da",
    "ud", "uds", "vd", "vds", "etc", "pág", "págs", "pag", "cap", "caps", "vol", "vols", "núm",
    "nº", "art", "arts", "fig", "figs", "ej", "aprox", "av", "avda", "c", "cía", "dpto",
    "gral", "excmo", "ilmo", "mons", "p", "pp", "s", "ss", "sta", "sto", "op", "cit", "ed", "eds",
    "trad", "coord", "ca", "cf", "vs", "ib", "ibid", "id", "a.c", "d.c", "a.m", "p.m",
    # inglés
    "mr", "mrs", "ms", "jr", "sr", "st", "mt", "inc", "ltd", "co", "corp", "e.g", "i.e", "approx",
    "dept", "est", "gen", "gov", "lt", "col", "capt", "sgt", "rev", "hon", "u.s", "u.k",
}

# Fin de frase: puntuación terminal + cierres opcionales + espacio + inicio plausible.
_BOUNDARY = re.compile(r"([.!?…]+)([\"'»”’)\]]*)(\s+)(?=[\"'«“‘(¿¡—–\-]*[A-ZÁÉÍÓÚÜÑ0-9])")


def split_sentences(text: str) -> list[SentenceSpan]:
    spans: list[SentenceSpan] = []
    if not text.strip():
        return spans
    start = 0
    for m in _BOUNDARY.finditer(text):
        end = m.end(2)
        punct = m.group(1)
        if punct == ".":
            # palabra previa al punto
            before = text[start:m.start(1)]
            word = re.search(r"([\w.]+)$", before)
            if word:
                w = word.group(1).lower()
                nxt = text[m.end(3):m.end(3) + 1]
                if w in ("no", "n") and nxt.isdigit():
                    continue
                if w in _ABBREV or (len(w) == 1 and w.isalpha()) or re.fullmatch(r"(\w\.)+\w", w):
                    continue
        if text[start:end].strip():
            spans.append(_trim(text, start, end))
        start = m.end(3)
    if text[start:].strip():
        spans.append(_trim(text, start, len(text)))
    return spans


def _trim(text: str, start: int, end: int) -> SentenceSpan:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return SentenceSpan(start=start, end=end)
