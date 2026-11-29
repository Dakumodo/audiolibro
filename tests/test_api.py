import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client():
    from audiolibro.app import create_app
    with TestClient(create_app()) as c:
        yield c


def _upload(client, path: Path):
    with open(path, "rb") as f:
        r = client.post("/api/books", files={"file": (path.name, f, "application/octet-stream")})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_upload_list_and_get(client, sample_epub, sample_pdf):
    eid = _upload(client, sample_epub)
    pid = _upload(client, sample_pdf)
    books = client.get("/api/books").json()
    assert {b["id"] for b in books} == {eid, pid}
    book = client.get(f"/api/books/{pid}").json()
    assert [c["title"] for c in book["chapters"] if not c["skipped"]] == ["Capítulo 1", "Capítulo 2"]
    assert client.get(f"/api/books/{pid}/cover").status_code == 200
    assert client.get(f"/api/books/{pid}/page/2.png").headers["content-type"] == "image/png"
    img = next(b for c in book["chapters"] for b in c["blocks"] if b["type"] == "image")
    assert client.get(f"/api/books/{pid}/images/{img['image']}").status_code == 200
    assert client.get(f"/api/books/{pid}/images/..%2Fbook.json").status_code in (400, 404)


def test_reject_bad_files(client, tmp_path):
    bad = tmp_path / "x.txt"
    bad.write_text("hola")
    with open(bad, "rb") as f:
        r = client.post("/api/books", files={"file": ("x.txt", f)})
    assert r.status_code == 400


def test_overrides_and_progress(client, sample_epub):
    bid = _upload(client, sample_epub)
    book = client.get(f"/api/books/{bid}").json()
    ch = next(c for c in book["chapters"] if c["title"] == "Capítulo 2")
    blk = ch["blocks"][1]
    r = client.patch(f"/api/books/{bid}", json={"chapters": {ch["id"]: {"title": "Dos"}},
                                                 "blocks": {blk["id"]: {"skipped": True}}})
    book = r.json()
    ch2 = next(c for c in book["chapters"] if c["id"] == ch["id"])
    assert ch2["title"] == "Dos" and ch2["blocks"][1]["skipped"]
    r = client.put(f"/api/progress/{bid}", json={"block_id": ch2["blocks"][0]["id"], "position": 1.5})
    assert r.json()["pct"] > 0
    assert client.get(f"/api/progress/{bid}").json()["position"] == 1.5
    assert client.get("/api/books").json()[0]["pct"] > 0


def test_settings_roundtrip(client):
    s = client.put("/api/settings", json={"fontSize": 22, "bogus": 1}).json()
    assert s["fontSize"] == 22 and "bogus" not in s


def test_delete(client, sample_epub):
    bid = _upload(client, sample_epub)
    client.delete(f"/api/books/{bid}")
    assert client.get(f"/api/books/{bid}").status_code == 404


@pytest.mark.network
def test_tts_block_and_cache(client, sample_epub):
    bid = _upload(client, sample_epub)
    book = client.get(f"/api/books/{bid}").json()
    blk = next(b for c in book["chapters"] if not c["skipped"] for b in c["blocks"] if b["type"] == "paragraph")
    req = {"book_id": bid, "block_id": blk["id"], "voice": "es-MX-DaliaNeural"}
    r1 = client.post("/api/tts/block", json=req).json()
    assert r1["marks"] and not r1["cached"]
    offs = [m["o"] for m in r1["marks"]]
    assert offs == sorted(offs)
    first = r1["marks"][0]
    assert blk["text"][first["s"]:first["e"]] == "Primer"
    audio = client.get(r1["audio"])
    assert audio.status_code == 200 and len(audio.content) > 1000
    r2 = client.post("/api/tts/block", json=req).json()
    assert r2["cached"]


@pytest.mark.network
def test_export_mp3_m4b(client, sample_epub, tmp_path):
    from mutagen.mp3 import MP3
    from mutagen.mp4 import MP4

    bid = _upload(client, sample_epub)
    book = client.get(f"/api/books/{bid}").json()
    chs = [c["id"] for c in book["chapters"] if c["title"] in ("Capítulo 2", "Capítulo 3")]
    job = client.post("/api/exports", json={"book_id": bid, "chapter_ids": chs, "voice": "es-MX-DaliaNeural",
                                             "mp3": True, "subtitles": True, "m4b": True, "zip": True,
                                             "out_dir": str(tmp_path / "out")}).json()
    for _ in range(120):
        st = client.get(f"/api/exports/{job['id']}").json()
        if st["status"] in ("done", "error"):
            break
        time.sleep(0.5)
    assert st["status"] == "done", st
    files = [Path(f) for f in st["files"]]
    mp3s = [f for f in files if f.suffix == ".mp3"]
    assert len(mp3s) == 2 and all(f.exists() for f in files)
    assert MP3(mp3s[0]).info.length > 1
    assert MP3(mp3s[0]).tags["TALB"].text[0] == "Libro EPUB de prueba"
    vtt = next(f for f in files if f.suffix == ".vtt").read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT") and "-->" in vtt
    m4b = next(f for f in files if f.suffix == ".m4b")
    total = sum(MP3(f).info.length for f in mp3s)
    assert abs(MP4(m4b).info.length - total) < 1.5
    assert any(f.suffix == ".zip" for f in files)
