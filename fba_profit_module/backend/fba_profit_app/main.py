from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from fba_profit_app.api.routes import router
from fba_profit_app.core.database import init_db
from fba_profit_app.core.errors import AppError
from fba_profit_app.core.responses import app_error_handler, validation_error_response


MODULE_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIST = MODULE_ROOT / "frontend" / "dist"


def create_app(database_url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app.state.database_url)
        yield

    app = FastAPI(title="FBA 利润计算模块", version="0.1.0", lifespan=lifespan)
    app.state.database_url = database_url
    app.add_exception_handler(AppError, app_error_handler)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_request: Request, exc: RequestValidationError):
        return validation_error_response(exc.errors())

    app.include_router(router)

    if (FRONTEND_DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index() -> HTMLResponse:
        index_file = FRONTEND_DIST / "index.html"
        if index_file.exists():
            return HTMLResponse(index_file.read_text(encoding="utf-8"))
        return HTMLResponse(
            """
            <!doctype html>
            <html lang="zh-CN">
              <head><meta charset="utf-8"><title>FBA 利润计算模块</title></head>
              <body style="font-family: system-ui, sans-serif; padding: 32px;">
                <h1>FBA 利润计算模块</h1>
                <p>后端已启动。前端开发请运行：</p>
                <pre>cd frontend && npm install && npm run dev</pre>
                <p>API 文档：<a href="/docs">/docs</a></p>
              </body>
            </html>
            """
        )

    return app


app = create_app()

