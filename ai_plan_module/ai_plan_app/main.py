from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from ai_plan_app.api.routes import router
from ai_plan_app.core.database import get_connection, init_db
from ai_plan_app.core.errors import AppError
from ai_plan_app.core.responses import app_error_handler, unhandled_error_handler, validation_error_response
from ai_plan_app.core.settings import database_url as default_database_url, seller_sprite_module_base_url
from ai_plan_app.services.plans import list_product_plans
from ai_plan_app.services.prompts import get_prompt_config


templates = Jinja2Templates(directory="ai_plan_app/templates")


def create_app(database_url: str | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(app.state.database_url)
        yield

    app = FastAPI(title="AI筛选与定方案模块", version="0.1.0", lifespan=lifespan)
    app.state.database_url = database_url or default_database_url()
    app.add_exception_handler(AppError, app_error_handler)
    app.add_exception_handler(Exception, unhandled_error_handler)

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_request: Request, exc: RequestValidationError):
        return validation_error_response(exc.errors())

    app.include_router(router)
    app.mount("/static", StaticFiles(directory="ai_plan_app/static"), name="static")

    @app.get("/settings", response_class=HTMLResponse, include_in_schema=False)
    def settings(request: Request) -> HTMLResponse:
        with get_connection(app.state.database_url) as conn:
            prompt_config = get_prompt_config(conn)
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "prompt_config": prompt_config,
            },
        )

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def index(request: Request) -> HTMLResponse:
        batch_id = request.query_params.get("batch_id")
        with get_connection(app.state.database_url) as conn:
            product_plans = list_product_plans(conn, batch_id=batch_id, page_size=100)["items"]
            prompt_config = get_prompt_config(conn)
        return templates.TemplateResponse(
            request,
            "index.html",
            {
                "product_plans": product_plans,
                "batch_id": batch_id or "",
                "seller_sprite_module_base_url": seller_sprite_module_base_url(),
                "prompt_config": prompt_config,
            },
        )

    return app


app = create_app()

