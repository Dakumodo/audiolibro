"""Arranque: `audiolibro` abre la app; `audiolibro inspect libro.pdf` muestra la extracción."""
from __future__ import annotations

import argparse
import logging
import socket
import sys
import threading
import time
import webbrowser

from .config import DEFAULT_PORT, HOST


def _free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind((HOST, port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise RuntimeError("No hay puertos libres")


def _wait_until_up(port: int, timeout: float = 15) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with socket.create_connection((HOST, port), timeout=0.5):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def run_app(port: int, browser: bool, dev: bool) -> None:
    import uvicorn

    port = _free_port(port)
    url = f"http://{HOST}:{port}"
    config = uvicorn.Config("audiolibro.app:app", host=HOST, port=port, log_level="info" if dev else "warning",
                            reload=False)
    server = uvicorn.Server(config)

    if browser:
        threading.Thread(target=lambda: (_wait_until_up(port) and webbrowser.open(url)), daemon=True).start()
        print(f"Audiolibro en {url}  (Ctrl+C para salir)")
        server.run()
        return

    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    if not _wait_until_up(port):
        print("El servidor no arrancó", file=sys.stderr)
        sys.exit(1)
    try:
        import webview

        webview.create_window("Audiolibro", url, width=1280, height=860, min_size=(720, 520))
        webview.start()
    except Exception as e:  # sin WebView2 u otro problema: usar el navegador
        print(f"No se pudo abrir la ventana nativa ({e}). Abriendo en el navegador: {url}")
        webbrowser.open(url)
        try:
            while t.is_alive():
                t.join(0.5)
        except KeyboardInterrupt:
            pass
    server.should_exit = True


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="audiolibro", description="Lector local de audiolibros EPUB/PDF")
    sub = parser.add_subparsers(dest="cmd")
    parser.add_argument("--browser", action="store_true", help="abrir en el navegador en lugar de ventana propia")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--dev", action="store_true", help="registro detallado")
    ins = sub.add_parser("inspect", help="muestra cómo se extrae y limpia un libro")
    ins.add_argument("file")
    ins.add_argument("--full", action="store_true", help="mostrar todos los párrafos")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO if args.dev else logging.WARNING)
    if args.cmd == "inspect":
        from .ingest.inspect_cli import inspect_file

        inspect_file(args.file, full=args.full)
        return
    run_app(args.port, args.browser, args.dev)


if __name__ == "__main__":
    main()
