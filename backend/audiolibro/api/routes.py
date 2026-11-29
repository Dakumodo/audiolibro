"""Endpoints HTTP de la aplicación."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from .. import library
from ..config import DEFAULT_VOICE, TTS_PREFETCH
from ..db import get_db
from ..export import jobs
from ..ingest.pdf import ScannedPDFError
from ..tts.engine import TTSError, VoiceParams, audio_path_for_key, synthesize
from ..tts.voices import default_voice_for, list_voices

router = APIRouter(prefix="/api")


def _book_or_404(book_id: str):
    try:
        return library.get_book(book_id)
    except FileNotFoundError:
        raise HTTPException(404, "Libro no encontrado")


def _safe_child(base: Path, name: str) -> Path:
    p = (base / name).resolve()
    if base.resolve() not in p.parents and p != base.resolve():
        raise HTTPException(400, "Ruta inválida")
    return p


# ------------------------------------------------------------------ biblioteca

@router.get("/books")
def books():
    return get_db().list_books()


@router.post("/books")
async def upload_book(file: UploadFile = File(...)):
    suffix = Path(file.filename or "libro").suffix.lower()
    if suffix not in (".pdf", ".epub"):
        raise HTTPException(400, "Solo se aceptan archivos .epub o .pdf")
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)
    try:
        book = await asyncio.to_thread(library.import_file, tmp_path, file.filename or tmp_path.name)
    except ScannedPDFError as e:
        raise HTTPException(422, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"No se pudo procesar el libro: {e}")
    finally:
        tmp_path.unlink(missing_ok=True)
    return {"id": book.id, "title": book.title}


@router.get("/books/{book_id}")
def get_book(book_id: str):
    book = _book_or_404(book_id)
    get_db().touch_book(book_id)
    return book.model_dump()


class BookPatch(BaseModel):
    title: str | None = None
    chapters: dict[str, dict] | None = None
    blocks: dict[str, dict] | None = None


@router.patch("/books/{book_id}")
def patch_book(book_id: str, patch: BookPatch):
    _book_or_404(book_id)
    book = library.update_overrides(book_id, patch.model_dump(exclude_none=True))
    return book.model_dump()


@router.post("/books/{book_id}/reextract")
async def reextract(book_id: str):
    _book_or_404(book_id)
    book = await asyncio.to_thread(library.reextract, book_id)
    return book.model_dump()


@router.delete("/books/{book_id}")
def delete_book(book_id: str):
    library.delete_book(book_id)
    return {"ok": True}


@router.get("/books/{book_id}/cover")
def cover(book_id: str):
    book = _book_or_404(book_id)
    if not book.cover:
        raise HTTPException(404)
    return FileResponse(_safe_child(library.book_dir(book_id), book.cover))


@router.get("/books/{book_id}/images/{name}")
def image(book_id: str, name: str):
    p = _safe_child(library.book_dir(book_id) / "images", name)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


@router.get("/books/{book_id}/page/{page}.png")
async def page_png(book_id: str, page: int, zoom: float = 1.5):
    try:
        p = await asyncio.to_thread(library.render_page, book_id, page, max(0.5, min(zoom, 4.0)))
    except (FileNotFoundError, IndexError):
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=86400"})


# ------------------------------------------------------------------ progreso y ajustes

class ProgressIn(BaseModel):
    block_id: str
    position: float = 0.0


@router.get("/progress/{book_id}")
def get_progress(book_id: str):
    return get_db().get_progress(book_id) or {}


@router.put("/progress/{book_id}")
def put_progress(book_id: str, p: ProgressIn):
    book = _book_or_404(book_id)
    pct = library.progress_pct(book, p.block_id)
    get_db().set_progress(book_id, p.block_id, p.position, pct)
    return {"ok": True, "pct": pct}


DEFAULT_SETTINGS = {
    "theme": "auto",
    "fontSize": 19,
    "playbackRate": 1.0,
    "autoScroll": True,
    "highlightWords": True,
    "readCaptions": False,
    "exportDir": str(Path.home() / "Music" / "Audiolibros"),
}


@router.get("/settings")
def get_settings():
    s = dict(DEFAULT_SETTINGS)
    s.update(get_db().get_setting("global", {}) or {})
    return s


@router.put("/settings")
def put_settings(values: dict):
    cur = get_settings()
    cur.update({k: v for k, v in values.items() if k in DEFAULT_SETTINGS})
    get_db().set_setting("global", cur)
    return cur


@router.get("/books/{book_id}/voice")
async def get_book_voice(book_id: str):
    book = _book_or_404(book_id)
    saved = get_db().get_setting(f"book:{book_id}:voice")
    if saved:
        return saved
    voice = DEFAULT_VOICE
    try:
        voice = default_voice_for(book.language, await list_voices()) or DEFAULT_VOICE
    except Exception:
        pass
    return {"voice": voice, "rate": 0, "pitch": 0}


class VoiceSettings(BaseModel):
    voice: str
    rate: int = 0
    pitch: int = 0


@router.put("/books/{book_id}/voice")
def put_book_voice(book_id: str, v: VoiceSettings):
    get_db().set_setting(f"book:{book_id}:voice", v.model_dump())
    return v


# ------------------------------------------------------------------ voz

@router.get("/voices")
async def voices(refresh: bool = False):
    try:
        return await list_voices(force=refresh)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"No se pudo obtener la lista de voces (¿sin conexión?): {e}")


class TTSBlockIn(BaseModel):
    book_id: str
    block_id: str
    voice: str
    rate: int = 0
    pitch: int = 0


@router.post("/tts/block")
async def tts_block(req: TTSBlockIn):
    book = _book_or_404(req.book_id)
    block = book.find_block(req.block_id)
    if block is None or not block.text.strip():
        raise HTTPException(404, "Bloque no encontrado")
    try:
        r = await synthesize(block.text, VoiceParams.from_values(req.voice, req.rate, req.pitch))
    except TTSError as e:
        raise HTTPException(503, str(e))
    return {"audio": f"/api/audio/{r.key}.mp3", "marks": r.marks, "duration": r.duration_ms,
            "cached": r.cached, "prefetch": TTS_PREFETCH}


class PreviewIn(BaseModel):
    voice: str
    rate: int = 0
    pitch: int = 0
    text: str | None = None


PREVIEW_TEXT = {
    "es": "Hola. Así sonará tu libro con esta voz. Espero que disfrutes la lectura.",
    "en": "Hello. This is how your book will sound with this voice. Enjoy the reading.",
    "pt": "Olá. É assim que o seu livro vai soar com esta voz.",
    "fr": "Bonjour. Voici comment votre livre sonnera avec cette voix.",
    "it": "Ciao. Ecco come suonerà il tuo libro con questa voce.",
    "de": "Hallo. So wird dein Buch mit dieser Stimme klingen.",
}


@router.post("/tts/preview")
async def tts_preview(req: PreviewIn):
    lang = req.voice.split("-")[0]
    text = (req.text or PREVIEW_TEXT.get(lang) or PREVIEW_TEXT["en"])[:400]
    try:
        r = await synthesize(text, VoiceParams.from_values(req.voice, req.rate, req.pitch))
    except TTSError as e:
        raise HTTPException(503, str(e))
    return {"audio": f"/api/audio/{r.key}.mp3"}


@router.get("/audio/{key}.mp3")
def audio(key: str):
    p = audio_path_for_key(key)
    if p is None:
        raise HTTPException(404)
    return FileResponse(p, media_type="audio/mpeg", headers={"Cache-Control": "max-age=31536000, immutable"})


@router.post("/books/{book_id}/cached")
def cached_status(book_id: str, v: VoiceSettings):
    """Qué capítulos están completos en caché para esta voz (escucha sin conexión)."""
    from ..tts.engine import cached as is_cached

    book = _book_or_404(book_id)
    params = VoiceParams.from_values(v.voice, v.rate, v.pitch)
    out = {}
    for ch in book.chapters:
        blocks = [b for b in ch.blocks if b.speakable]
        if blocks:
            n = sum(1 for b in blocks if is_cached(b.text, params))
            out[ch.id] = round(n / len(blocks), 3)
    return out


# ------------------------------------------------------------------ exportación

class ExportIn(BaseModel):
    book_id: str
    chapter_ids: list[str]
    voice: str
    rate: int = 0
    pitch: int = 0
    mp3: bool = True
    subtitles: bool = True
    m4b: bool = False
    zip: bool = False
    out_dir: str = ""


@router.post("/exports")
async def start_export(req: ExportIn):
    _book_or_404(req.book_id)
    settings = get_settings()
    job = jobs.start_job(jobs.ExportOptions(**req.model_dump()), Path(req.out_dir or settings["exportDir"]))
    return job.public()


@router.get("/exports")
def export_list(book_id: str | None = None):
    return [j.public() for j in jobs.list_jobs(book_id)]


@router.get("/exports/{job_id}")
def export_status(job_id: str):
    job = jobs.get_job(job_id)
    if not job:
        raise HTTPException(404)
    return job.public()


@router.get("/exports/{job_id}/events")
async def export_events(job_id: str, request: Request):
    job = jobs.get_job(job_id)
    if not job:
        raise HTTPException(404)

    async def gen():
        last = None
        while True:
            if await request.is_disconnected():
                break
            data = json.dumps(job.public(), ensure_ascii=False)
            if data != last:
                yield f"data: {data}\n\n"
                last = data
            if job.status in ("done", "error", "cancelled"):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@router.delete("/exports/{job_id}")
def export_cancel(job_id: str):
    return {"cancelled": jobs.cancel_job(job_id)}


@router.get("/exports/{job_id}/file")
def export_file(job_id: str, path: str):
    job = jobs.get_job(job_id)
    if not job or path not in job.files:
        raise HTTPException(404)
    p = Path(path)
    return FileResponse(p, filename=p.name)


@router.post("/exports/{job_id}/open")
def export_open_folder(job_id: str):
    job = jobs.get_job(job_id)
    if not job or not job.out_dir:
        raise HTTPException(404)
    _open_folder(job.out_dir)
    return {"ok": True}


def _open_folder(path: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])
