"""Cola de trabajos de exportación en segundo plano."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from ..library import book_dir, get_book
from ..tts.engine import VoiceParams
from .audio import build_chapter_mp3, build_m4b, build_zip, safe_name, synth_chapter

log = logging.getLogger(__name__)


@dataclass
class ExportOptions:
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


@dataclass
class Job:
    id: str
    options: ExportOptions
    status: str = "pending"  # pending | running | done | error | cancelled
    phase: str = "En cola"
    done: int = 0
    total: int = 0
    error: str = ""
    files: list[str] = field(default_factory=list)
    out_dir: str = ""
    created: float = field(default_factory=time.time)
    task: asyncio.Task | None = None

    def public(self) -> dict:
        d = {k: getattr(self, k) for k in ("id", "status", "phase", "done", "total", "error", "out_dir", "created")}
        d["files"] = list(self.files)
        d["book_id"] = self.options.book_id
        d["percent"] = round(100 * self.done / self.total, 1) if self.total else 0
        return d


_jobs: dict[str, Job] = {}


def get_job(job_id: str) -> Job | None:
    return _jobs.get(job_id)


def list_jobs(book_id: str | None = None) -> list[Job]:
    jobs = sorted(_jobs.values(), key=lambda j: j.created, reverse=True)
    return [j for j in jobs if not book_id or j.options.book_id == book_id]


def start_job(opts: ExportOptions, default_dir: Path) -> Job:
    job = Job(id=uuid.uuid4().hex[:12], options=opts)
    _jobs[job.id] = job
    job.task = asyncio.create_task(_run(job, default_dir))
    return job


def cancel_job(job_id: str) -> bool:
    job = _jobs.get(job_id)
    if job and job.task and not job.task.done():
        job.task.cancel()
        return True
    return False


def _cover(book) -> Path | None:
    if not book.cover:
        return None
    p = book_dir(book.id) / book.cover
    return p if p.exists() else None


async def _run(job: Job, default_dir: Path) -> None:
    o = job.options
    try:
        book = get_book(o.book_id)
        chapters = [c for c in book.chapters if c.id in set(o.chapter_ids)]
        if not chapters:
            raise ValueError("No hay capítulos seleccionados")
        out = Path(o.out_dir) if o.out_dir else default_dir
        out = out / safe_name(book.title)
        out.mkdir(parents=True, exist_ok=True)
        job.out_dir = str(out)
        job.total = sum(1 for c in chapters for b in c.blocks if b.speakable) + len(chapters)
        job.status = "running"
        params = VoiceParams.from_values(o.voice, o.rate, o.pitch)
        cover = _cover(book)

        def tick(n: int) -> None:
            job.done += n

        built = []
        all_index = {c.id: i + 1 for i, c in enumerate(book.chapters)}
        for c in chapters:
            job.phase = f"Generando voz: {c.title}"
            results = await synth_chapter(c, params, tick)
            if not results:
                tick(1)
                continue
            job.phase = f"Uniendo audio: {c.title}"
            ca = await build_chapter_mp3(book, c, all_index[c.id], len(book.chapters), results, out, cover,
                                         o.subtitles)
            built.append(ca)
            tick(1)
            job.files += [str(p) for p in (ca.mp3, ca.vtt, ca.lrc) if p]
        if o.m4b and built:
            job.phase = "Creando audiolibro M4B"
            m4b = await build_m4b(book, built, out / f"{safe_name(book.title)}.m4b", cover)
            job.files.append(str(m4b))
        if o.zip and built:
            job.phase = "Comprimiendo ZIP"
            files = [p for ca in built for p in (ca.mp3, ca.vtt, ca.lrc) if p]
            if cover:
                files.append(cover)
            z = await asyncio.to_thread(build_zip, files, out / f"{safe_name(book.title)}.zip")
            job.files.append(str(z))
        if not o.mp3:
            # el usuario solo quería M4B/ZIP: los MP3 sueltos eran intermedios
            for ca in built:
                for p in (ca.mp3, ca.vtt, ca.lrc):
                    if p and p.exists():
                        p.unlink()
                        job.files = [f for f in job.files if f != str(p)]
        job.done = job.total
        job.status = "done"
        job.phase = "Terminado"
    except asyncio.CancelledError:
        job.status = "cancelled"
        job.phase = "Cancelado"
    except Exception as e:  # noqa: BLE001
        log.exception("Exportación fallida")
        job.status = "error"
        job.error = str(e)
        job.phase = "Error"
