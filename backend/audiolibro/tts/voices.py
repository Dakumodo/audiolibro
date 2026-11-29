"""Catálogo de voces de Edge con caché local (sirve sin conexión si ya se descargó)."""
from __future__ import annotations

import json
import time

import edge_tts

from ..config import VOICES_CACHE_HOURS, data_dir

_memory: list[dict] | None = None
_memory_at = 0.0


def _simplify(v: dict) -> dict:
    tag = v.get("VoiceTag") or {}
    friendly = v.get("FriendlyName") or v["ShortName"]
    name = v["ShortName"].split("-", 2)[-1].replace("Neural", "")
    return {
        "id": v["ShortName"],
        "name": name,
        "locale": v["Locale"],
        "language": v["Locale"].split("-")[0],
        "localeName": v.get("LocaleName") or v["Locale"],
        "gender": v.get("Gender", ""),
        "multilingual": "Multilingual" in v["ShortName"],
        "personalities": tag.get("VoicePersonalities", []),
        "friendly": friendly,
    }


async def list_voices(force: bool = False) -> list[dict]:
    global _memory, _memory_at
    if _memory and not force and time.time() - _memory_at < VOICES_CACHE_HOURS * 3600:
        return _memory
    cache = data_dir() / "voices.json"
    stale: list[dict] | None = None
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            stale = data["voices"]
            if not force and time.time() - data["at"] < VOICES_CACHE_HOURS * 3600:
                _memory, _memory_at = stale, data["at"]
                return stale
        except Exception:
            stale = None
    try:
        raw = await edge_tts.list_voices()
        voices = sorted((_simplify(v) for v in raw), key=lambda v: (v["locale"], v["name"]))
        cache.write_text(json.dumps({"at": time.time(), "voices": voices}, ensure_ascii=False), encoding="utf-8")
        _memory, _memory_at = voices, time.time()
        return voices
    except Exception:
        if stale:
            return stale
        raise


def default_voice_for(language: str, voices: list[dict]) -> str | None:
    preferred = {
        "es": ["es-MX-DaliaNeural", "es-ES-ElviraNeural", "es-MX-JorgeNeural"],
        "en": ["en-US-AvaMultilingualNeural", "en-US-EmmaMultilingualNeural", "en-US-AriaNeural"],
        "pt": ["pt-BR-FranciscaNeural"],
        "fr": ["fr-FR-DeniseNeural"],
        "it": ["it-IT-ElsaNeural"],
        "de": ["de-DE-KatjaNeural"],
    }
    ids = {v["id"] for v in voices}
    for cand in preferred.get(language, []):
        if cand in ids:
            return cand
    same = [v["id"] for v in voices if v["language"] == language]
    return same[0] if same else None
