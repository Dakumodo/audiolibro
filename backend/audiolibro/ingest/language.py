"""Detección muy simple de idioma por palabras frecuentes (es/en/pt/fr/it/de)."""
from __future__ import annotations

import re
from collections import Counter

_STOP = {
    "es": "de la que el en y a los se del las un por con no una su para es al lo como más pero sus le ya o fue",
    "en": "the of and to in a is that it was for on with as he his be at by i had not are but from this",
    "pt": "de a o que e do da em um para é com não uma os no se na por mais as dos como mas foi ao",
    "fr": "de la le et les des en un du une que est pour qui dans par sur pas au plus ne se il elle",
    "it": "di e il la che per un in è del della non una con i si da sono al le gli come ma più",
    "de": "der die und in den von zu das mit sich des auf für ist im dem nicht ein eine als auch es an",
}
_SETS = {k: set(v.split()) for k, v in _STOP.items()}


def detect_language(text: str) -> str:
    words = re.findall(r"[a-záéíóúüñçàèìòùâêôãõäöß]+", text.lower()[:200_000])
    if len(words) < 20:
        return ""
    counts = Counter(words)
    scores = {lang: sum(counts[w] for w in stop) for lang, stop in _SETS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else ""
