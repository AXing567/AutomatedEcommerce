from __future__ import annotations

import html
import json
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

from compliance_app.api.routes import router
from compliance_app.core.database import init_db
from compliance_app.core.errors import AppError
from compliance_app.core.responses import app_error_handler, unhandled_error_handler, validation_error_response
from compliance_app.core.settings import database_url as default_database_url
from compliance_app.services.upstream import AIPlanModuleClient

APP_DIR = Path(__file__).resolve().parent


def create_app(database_url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app.state.database_url)
        yield

    app = FastAPI(title="合规/IP预筛模块", version="0.1.0", lifespan=lifespan)
    app.state.database_url = database_url or default_database_url()
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_request: Request, exc: RequestValidationError):
        return validation_error_response(exc.errors())

    app.include_router(router)
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

    @app.get("/", include_in_schema=False)
    def index() -> HTMLResponse:
        return HTMLResponse(render_index_html(), headers={"Cache-Control": "no-store"})

    @app.get("/settings", include_in_schema=False)
    def settings_page() -> FileResponse:
        return FileResponse(APP_DIR / "templates" / "settings.html", headers={"Cache-Control": "no-store"})

    return app


app = create_app()


def render_index_html() -> str:
    template = (APP_DIR / "templates" / "index.html").read_text(encoding="utf-8")
    bootstrap = _load_initial_batch()
    batch = bootstrap.get("latest_batch") or {}
    batch_id = str(batch.get("batch_id") or "")
    if batch_id:
        label = " / ".join(str(value) for value in (batch.get("batch_id"), batch.get("site_code"), batch.get("batch_status"), batch.get("store_name")) if value)
        option = f'<option value="{html.escape(batch_id, quote=True)}" selected>{html.escape(label)}</option>'
        status = f"已选择最新批次 {batch_id}"
        current = batch_id
    else:
        option = '<option value="">正在加载批次...</option>'
        status = "就绪"
        current = "未选择"
    return (
        template.replace("__INITIAL_BATCH_OPTION__", option)
        .replace("__INITIAL_STATUS_TEXT__", html.escape(status))
        .replace("__INITIAL_CURRENT_BATCH_TEXT__", html.escape(current))
        .replace("__BOOTSTRAP_JSON__", html.escape(json.dumps(bootstrap, ensure_ascii=False), quote=False))
    )


def _load_initial_batch() -> dict[str, object]:
    try:
        data = AIPlanModuleClient(timeout_seconds=3).list_batches(page=1, page_size=1, sort_by="id", sort_order="desc", has_candidates=True)
        items = data.get("items") or []
        return {"latest_batch": items[0] if items else None}
    except Exception as exc:
        return {"latest_batch": None, "batch_error": str(exc)}
