"""Aplicación FastAPI: API + interfaz web compilada."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router
from .config import static_dir


def create_app() -> FastAPI:
    app = FastAPI(title="Audiolibro", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.include_router(router)

    static = static_dir()
    assets = static / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return HTMLResponse("No encontrado", status_code=404)
        target = (static / path).resolve() if path else None
        if target and target.is_file() and static.resolve() in target.parents:
            return FileResponse(target)
        index = static / "index.html"
        if index.exists():
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        return HTMLResponse(
            "<h1>Audiolibro</h1><p>La interfaz no está compilada. Ejecuta <code>npm run build</code> en "
            "<code>frontend/</code>.</p>", status_code=503)

    return app


app = create_app()
