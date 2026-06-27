from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.routes import router
from app.core.database import get_connection, init_db
from app.core.errors import AppError
from app.core.responses import app_error_handler, validation_error_response
from app.services.seller_sprite import list_candidates, list_tasks


PROJECT_ROOT = Path(__file__).resolve().parents[1]
templates = Jinja2Templates(directory=str(PROJECT_ROOT / "app" / "templates"))


def create_app(database_url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app.state.database_url)
        yield

    app = FastAPI(title="卖家精灵选品模块", version="0.2.0", lifespan=lifespan)
    app.state.database_url = database_url
    app.add_exception_handler(AppError, app_error_handler)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_request: Request, exc: RequestValidationError):
        return validation_error_response(exc.errors())

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=str(PROJECT_ROOT / "app" / "static")), name="static")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index(request: Request) -> HTMLResponse:
        with get_connection(app.state.database_url) as conn:
            batches = conn.execute("SELECT * FROM batches ORDER BY id DESC").fetchall()
            tasks = list_tasks(conn)
            selected_batch_id = request.query_params.get("batch_id") or latest_batch_with_candidates(conn)
            candidates = list_candidates(conn, batch_id=selected_batch_id) if selected_batch_id else []
        return templates.TemplateResponse(
            request,
            "selection.html",
            {"batches": batches, "candidates": candidates, "tasks": tasks, "selected_batch_id": selected_batch_id},
        )

    return app


app = create_app()


def latest_batch_with_candidates(conn) -> str | None:
    row = conn.execute(
        """
        SELECT b.batch_id
        FROM batches b
        WHERE EXISTS (SELECT 1 FROM candidates c WHERE c.batch_id = b.batch_id)
        ORDER BY b.id DESC
        LIMIT 1
        """
    ).fetchone()
    return row["batch_id"] if row else None
