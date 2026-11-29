"""Síntesis de voz con edge-tts, caché en disco y marcas de tiempo por palabra."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

import edge_tts

from ..config import TTS_CONCURRENCY, TTS_RETRIES, audio_cache_dir

log = logging.getLogger(__name__)

_semaphore: asyncio.Semaphore | None = None
_key_locks: dict[str, asyncio.Lock] = {}


class TTSError(RuntimeError):
    pass


@dataclass
class VoiceParams:
    voice: str
    rate: str = "+0%"
    pitch: str = "+0Hz"
    volume: str = "+0%"

    @classmethod
    def from_values(cls, voice: str, rate: int | str = 0, pitch: int | str = 0, volume: int | str = 0) -> "VoiceParams":
        return cls(voice=voice, rate=_signed(rate, "%"), pitch=_signed(pitch, "Hz"), volume=_signed(volume, "%"))


def _signed(v: int | str, unit: str) -> str:
    if isinstance(v, str) and v.endswith(unit):
        return v
    n = int(float(v))
    return f"{'+' if n >= 0 else '-'}{abs(n)}{unit}"


@dataclass
class SynthResult:
    key: str
    audio_path: Path
    marks: list[dict]  # {o: inicio ms, d: duración ms, s: char inicio, e: char fin}
    duration_ms: int
    cached: bool


def _sem() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(TTS_CONCURRENCY)
    return _semaphore


def prepare_text(text: str) -> str:
    """Ajustes mínimos para que la voz lea con naturalidad."""
    t = text.replace("—", ", ").replace("–", ", ") if re.match(r"^\s*[—–]", text) else text
    t = re.sub(r"^\s*,\s*", "", t)
    t = re.sub(r"https?://\S+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def cache_key(text: str, p: VoiceParams) -> str:
    raw = "\x1f".join([text, p.voice, p.rate, p.pitch, p.volume, "v1"])
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _paths(key: str) -> tuple[Path, Path]:
    d = audio_cache_dir() / key[:2]
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{key}.mp3", d / f"{key}.json"


def audio_path_for_key(key: str) -> Path | None:
    if not re.fullmatch(r"[0-9a-f]{40}", key):
        return None
    mp3, _ = _paths(key)
    return mp3 if mp3.exists() else None


def cached(text: str, p: VoiceParams) -> SynthResult | None:
    key = cache_key(text, p)
    mp3, meta = _paths(key)
    if mp3.exists() and meta.exists():
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
            return SynthResult(key, mp3, m["marks"], m["duration_ms"], True)
        except Exception:
            return None
    return None


def align_marks(text: str, words: list[dict]) -> list[dict]:
    """Ubica cada palabra reportada por el servicio dentro del texto original."""
    out = []
    cursor = 0
    low = text.lower()
    for w in words:
        word = w["text"]
        idx = text.find(word, cursor)
        if idx < 0:
            idx = low.find(word.lower(), cursor)
        if idx < 0 or idx - cursor > 80:
            # no encontrado cerca: aproximamos con el siguiente token alfanumérico
            m = re.search(r"\w+", text[cursor:])
            if m:
                idx, end = cursor + m.start(), cursor + m.end()
            else:
                idx, end = cursor, cursor
        else:
            end = idx + len(word)
        out.append({"o": w["o"], "d": w["d"], "s": idx, "e": end})
        cursor = end
    return out


def _mp3_duration_ms(path: Path) -> int:
    try:
        from mutagen.mp3 import MP3
        return int(MP3(path).info.length * 1000)
    except Exception:
        return 0


async def synthesize(text: str, params: VoiceParams) -> SynthResult:
    """Devuelve el audio (de la caché o recién sintetizado) y sus marcas."""
    hit = cached(text, params)
    if hit:
        return hit
    key = cache_key(text, params)
    lock = _key_locks.setdefault(key, asyncio.Lock())
    async with lock:
        hit = cached(text, params)
        if hit:
            return hit
        spoken = prepare_text(text)
        if not spoken:
            raise TTSError("Texto vacío")
        last_err: Exception | None = None
        for attempt in range(TTS_RETRIES):
            try:
                async with _sem():
                    audio, words = await _stream(spoken, params)
                if not audio:
                    raise TTSError("El servicio no devolvió audio")
                break
            except Exception as e:  # red, 429, websockets…
                last_err = e
                log.warning("TTS intento %s falló: %s", attempt + 1, e)
                await asyncio.sleep(1.5 * (2 ** attempt))
        else:
            raise TTSError(f"No se pudo sintetizar la voz: {last_err}")

        mp3, meta = _paths(key)
        tmp = mp3.with_suffix(".part")
        tmp.write_bytes(audio)
        tmp.replace(mp3)
        marks = align_marks(text, words)
        duration = _mp3_duration_ms(mp3) or (marks[-1]["o"] + marks[-1]["d"] if marks else 0)
        meta.write_text(json.dumps({"marks": marks, "duration_ms": duration, "voice": params.voice}), encoding="utf-8")
        _key_locks.pop(key, None)
        return SynthResult(key, mp3, marks, duration, False)


async def _stream(text: str, p: VoiceParams) -> tuple[bytes, list[dict]]:
    comm = edge_tts.Communicate(text, p.voice, rate=p.rate, pitch=p.pitch, volume=p.volume, boundary="WordBoundary")
    chunks: list[bytes] = []
    words: list[dict] = []
    async for ev in comm.stream():
        if ev["type"] == "audio":
            chunks.append(ev["data"])
        elif ev["type"] == "WordBoundary":
            words.append({"o": ev["offset"] // 10_000, "d": ev["duration"] // 10_000, "text": ev["text"]})
    return b"".join(chunks), words
