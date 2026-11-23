"""Serviço web do estúdio: API em /api, arquivos em /media e /library, interface React em /.

    uv run studio web            # só a API e a interface
    uv run studio up --web       # workers + orquestrador + web, num terminal

A API é uma camada fina: cada rota chama uma função que já existe (orquestrador, desenvolvimento,
repositório). Regra de negócio quebrada vira 409, id inexistente 404, dado inválido 422.
"""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from studio.api.routes import clients, events, interviews, series, stories, system, workers
from studio.api.views import NotFound
from studio.config import settings
from studio.pipeline.development import BibleInvalid


def create_app() -> FastAPI:
    app = FastAPI(title="Revisio Studio", version="0.5.0",
                  description="API do estúdio de animatics: histórias, séries, aprovações e eventos ao vivo.")
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(NotFound)
    async def not_found(request: Request, exc: NotFound):
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(BibleInvalid)
    async def bible_invalid(request: Request, exc: BibleInvalid):
        return JSONResponse(status_code=422, content={"detail": str(exc), "problems": exc.problems})

    @app.exception_handler(ValidationError)
    async def invalid(request: Request, exc: ValidationError):
        return JSONResponse(status_code=422, content={"detail": exc.errors(include_url=False)})

    @app.exception_handler(ValueError)
    async def conflict(request: Request, exc: ValueError):
        return JSONResponse(status_code=409, content={"detail": str(exc)})

    for module in (system, clients, stories, series, interviews, workers, events):
        app.include_router(module.router, prefix="/api")

    for prefix, folder in (("/media", settings.data_dir), ("/library", settings.library_dir)):
        folder.mkdir(parents=True, exist_ok=True)
        app.mount(prefix, StaticFiles(directory=folder), name=prefix.strip("/"))

    dist = settings.web_dist
    if (dist / "index.html").exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            """Qualquer rota que não é da API devolve o app React (as rotas são do navegador)."""
            file = (dist / path).resolve()
            if path and file.is_file() and file.is_relative_to(dist.resolve()):
                return FileResponse(file)
            return FileResponse(dist / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def no_ui():
            return JSONResponse({"detail": "Interface não compilada: rode `cd web && npm install && npm run build`. "
                                           "A API está em /docs."})
    return app
