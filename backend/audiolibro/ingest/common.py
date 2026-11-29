"""Normalización de texto compartida por los extractores."""
from __future__ import annotations

import re
import unicodedata

_LIGATURES = {
    "\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl",
    "\ufb05": "st", "\ufb06": "st",
}
_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"), None)
_SPACES = re.compile(r"[ \t\u00a0\u2000-\u200a\u202f\u205f\u3000]+")
_HYPHENS = "-\u2010\u2011\u00ad"

TERMINAL_PUNCT = tuple(".!?…:;\"'»”’)]")


def normalize(text: str) -> str:
    """Limpia ligaduras, caracteres invisibles y espacios redundantes."""
    if not text:
        return ""
    text = unicodedata.normalize("NFC", text)
    for k, v in _LIGATURES.items():
        if k in text:
            text = text.replace(k, v)
    text = text.translate(_INVISIBLE)
    text = text.replace("\r", "\n")
    text = _SPACES.sub(" ", text)
    text = re.sub(r" *\n *", "\n", text)
    return text.strip()


def collapse(text: str) -> str:
    """Normaliza y convierte cualquier salto de línea en un espacio."""
    return re.sub(r"\s+", " ", normalize(text)).strip()


def starts_lower(text: str) -> bool:
    t = text.lstrip(" \"'«“‘(—–-")
    return bool(t) and t[0].islower()


def ends_sentence(text: str) -> bool:
    return text.rstrip().endswith(TERMINAL_PUNCT)


def join_lines(lines: list[str]) -> str:
    """Une líneas de un párrafo quitando guiones de corte de palabra."""
    out = ""
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if not out:
            out = line
            continue
        out = join_fragments(out, line)
    return out


def join_fragments(a: str, b: str) -> str:
    """Une dos fragmentos; si `a` termina en guion de corte y `b` sigue en minúscula, une la palabra."""
    a = a.rstrip()
    b = b.lstrip()
    if not a:
        return b
    if not b:
        return a
    if len(a) >= 2 and a[-1] in _HYPHENS and a[-2].isalpha() and b[0].islower():
        return a[:-1] + b
    return a + " " + b


_ROMAN = re.compile(r"^(?=[mdclxvi])m{0,4}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})$", re.I)


def is_page_number(text: str) -> bool:
    t = text.strip().strip("-–—·•|[]() ").strip()
    if not t:
        return False
    t = re.sub(r"^(page|p[aá]gina|p[aá]g|p)\.?\s*", "", t, flags=re.I)
    t = re.sub(r"\s*(de|of|/)\s*\d+$", "", t, flags=re.I)
    return t.isdigit() and len(t) <= 4 or bool(_ROMAN.match(t))


def fingerprint(text: str) -> str:
    """Huella para detectar líneas repetidas (encabezados/pies) ignorando números."""
    t = text.lower()
    t = re.sub(r"\d+", "#", t)
    t = re.sub(r"\b[mdclxvi]+\b", "#", t)
    t = re.sub(r"[^\w#]+", "", t)
    return t
