"""Construcción de archivos de audio: capítulos MP3, subtítulos VTT/LRC y M4B con capítulos."""
from __future__ import annotations

import asyncio
import re
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Awaitable, Callable

import imageio_ffmpeg

from ..config import PARAGRAPH_GAP_MS, audio_cache_dir
from ..models import Book, Chapter
from ..tts.engine import SynthResult, VoiceParams, synthesize

ProgressCb = Callable[[int], Awaitable[None] | None]


@dataclass
class ChapterAudio:
    chapter: Chapter
    index: int
    mp3: Path
    duration_ms: int
    vtt: Path | None = None
    lrc: Path | None = None
    cues: list[tuple[int, int, str]] = field(default_factory=list)


def ffmpeg_exe() -> str:
    return imageio_ffmpeg.get_ffmpeg_exe()


async def run_ffmpeg(args: list[str]) -> None:
    cmd = [ffmpeg_exe(), "-hide_banner", "-loglevel", "error", "-y", *args]
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    proc = await asyncio.to_thread(subprocess.run, cmd, capture_output=True, creationflags=flags)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg falló: {proc.stderr.decode('utf-8', 'replace')[-800:]}")


async def silence_mp3(ms: int = PARAGRAPH_GAP_MS) -> Path:
    out = audio_cache_dir() / f"silence_{ms}.mp3"
    if not out.exists():
        await run_ffmpeg(["-f", "lavfi", "-i", "anullsrc=r=24000:cl=mono", "-t", f"{ms / 1000:.3f}",
                          "-c:a", "libmp3lame", "-b:a", "48k", str(out)])
    return out


def safe_name(text: str, limit: int = 80) -> str:
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text)
    t = re.sub(r"\s+", " ", t).strip().rstrip(".")
    return (t[:limit].rstrip() or "sin_titulo")


def _concat_list(paths: list[Path], list_file: Path) -> None:
    lines = []
    for p in paths:
        s = str(p.resolve()).replace("\\", "/").replace("'", "'\\''")
        lines.append(f"file '{s}'")
    list_file.write_text("\n".join(lines), encoding="utf-8")


def sentence_cues(text: str, sentences, marks: list[dict], offset_ms: int) -> list[tuple[int, int, str]]:
    cues = []
    for s in sentences:
        inside = [m for m in marks if s.start <= m["s"] < s.end]
        if not inside:
            continue
        start = offset_ms + inside[0]["o"]
        end = offset_ms + inside[-1]["o"] + inside[-1]["d"]
        cues.append((start, max(end, start + 300), text[s.start:s.end]))
    return cues


def _ts(ms: int, sep: str = ".") -> str:
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms_ = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms_:03d}"


def write_vtt(cues: list[tuple[int, int, str]], path: Path) -> None:
    out = ["WEBVTT", ""]
    for i, (a, b, t) in enumerate(cues, 1):
        out += [str(i), f"{_ts(a)} --> {_ts(b)}", t, ""]
    path.write_text("\n".join(out), encoding="utf-8")


def write_lrc(cues: list[tuple[int, int, str]], path: Path, title: str, artist: str) -> None:
    out = [f"[ti:{title}]", f"[ar:{artist}]"]
    for a, _, t in cues:
        m, rem = divmod(a, 60_000)
        out.append(f"[{m:02d}:{rem // 1000:02d}.{(rem % 1000) // 10:02d}]{t}")
    path.write_text("\n".join(out), encoding="utf-8")


async def synth_chapter(chapter: Chapter, params: VoiceParams, on_block: ProgressCb | None = None) -> list[tuple]:
    """Sintetiza todos los bloques legibles del capítulo. Devuelve [(bloque, SynthResult)]."""
    blocks = [b for b in chapter.blocks if b.speakable]

    async def one(b):
        r = await synthesize(b.text, params)
        if on_block:
            res = on_block(1)
            if asyncio.iscoroutine(res):
                await res
        return b, r

    return list(await asyncio.gather(*(one(b) for b in blocks)))


async def build_chapter_mp3(book: Book, chapter: Chapter, index: int, total: int, results: list[tuple],
                            out_dir: Path, cover: Path | None, subtitles: bool) -> ChapterAudio:
    gap = await silence_mp3()
    pieces: list[Path] = []
    cues: list[tuple[int, int, str]] = []
    offset = 0
    for i, (block, r) in enumerate(results):
        r: SynthResult
        if i:
            pieces.append(gap)
            offset += PARAGRAPH_GAP_MS
        pieces.append(r.audio_path)
        cues += sentence_cues(block.text, block.sentences, r.marks, offset)
        offset += r.duration_ms
    base = f"{index:03d} - {safe_name(chapter.title)}"
    mp3 = out_dir / f"{base}.mp3"
    list_file = out_dir / f".{index:03d}.concat.txt"
    _concat_list(pieces, list_file)
    try:
        await run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file), "-c", "copy", str(mp3)])
    except RuntimeError:
        await run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file), "-c:a", "libmp3lame", "-b:a", "64k", str(mp3)])
    finally:
        list_file.unlink(missing_ok=True)
    tag_mp3(mp3, book, chapter.title, index, total, cover)
    ca = ChapterAudio(chapter, index, mp3, offset, cues=cues)
    if subtitles:
        ca.vtt = out_dir / f"{base}.vtt"
        ca.lrc = out_dir / f"{base}.lrc"
        write_vtt(cues, ca.vtt)
        write_lrc(cues, ca.lrc, chapter.title, book.author)
    return ca


def _cover_mime(path: Path) -> str:
    return "image/png" if path.suffix.lower() == ".png" else "image/jpeg"


def tag_mp3(path: Path, book: Book, title: str, track: int, total: int, cover: Path | None) -> None:
    from mutagen.id3 import APIC, ID3, TALB, TCON, TIT2, TPE1, TRCK, ID3NoHeaderError

    try:
        tags = ID3(path)
    except ID3NoHeaderError:
        tags = ID3()
    tags.add(TIT2(encoding=3, text=title))
    tags.add(TALB(encoding=3, text=book.title))
    if book.author:
        tags.add(TPE1(encoding=3, text=book.author))
    tags.add(TRCK(encoding=3, text=f"{track}/{total}"))
    tags.add(TCON(encoding=3, text="Audiobook"))
    if cover and cover.exists() and cover.suffix.lower() in (".jpg", ".jpeg", ".png"):
        tags.add(APIC(encoding=3, mime=_cover_mime(cover), type=3, desc="Cover", data=cover.read_bytes()))
    tags.save(path)


def _ffmeta_escape(s: str) -> str:
    return re.sub(r"([=;#\\\n])", r"\\\1", s)


async def build_m4b(book: Book, chapters: list[ChapterAudio], out_path: Path, cover: Path | None) -> Path:
    list_file = out_path.with_suffix(".concat.txt")
    meta_file = out_path.with_suffix(".ffmeta.txt")
    _concat_list([c.mp3 for c in chapters], list_file)
    meta = [";FFMETADATA1", f"title={_ffmeta_escape(book.title)}", f"album={_ffmeta_escape(book.title)}"]
    if book.author:
        meta.append(f"artist={_ffmeta_escape(book.author)}")
    meta.append("genre=Audiobook")
    start = 0
    for c in chapters:
        end = start + c.duration_ms
        meta += ["", "[CHAPTER]", "TIMEBASE=1/1000", f"START={start}", f"END={end}",
                 f"title={_ffmeta_escape(c.chapter.title)}"]
        start = end
    meta_file.write_text("\n".join(meta) + "\n", encoding="utf-8")
    try:
        await run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(list_file), "-i", str(meta_file),
                          "-map", "0:a", "-map_metadata", "1", "-map_chapters", "1",
                          "-c:a", "aac", "-b:a", "64k", "-movflags", "+faststart", "-f", "mp4", str(out_path)])
    finally:
        list_file.unlink(missing_ok=True)
        meta_file.unlink(missing_ok=True)
    try:
        from mutagen.mp4 import MP4, MP4Cover

        m = MP4(out_path)
        m["stik"] = [2]  # audiolibro
        if cover and cover.exists() and cover.suffix.lower() in (".jpg", ".jpeg", ".png"):
            fmt = MP4Cover.FORMAT_PNG if cover.suffix.lower() == ".png" else MP4Cover.FORMAT_JPEG
            m["covr"] = [MP4Cover(cover.read_bytes(), imageformat=fmt)]
        m.save()
    except Exception:
        pass
    return out_path


def build_zip(files: list[Path], out_path: Path) -> Path:
    with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_STORED) as z:
        for f in files:
            if f and f.exists():
                z.write(f, arcname=f.name)
    return out_path
