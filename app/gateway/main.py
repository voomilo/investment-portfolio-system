import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from strawberry.fastapi import GraphQLRouter

from app.bootstrap import ClientRuntime
from app.common.config import Settings
from app.common.observability import configure_logging, execution_context
from app.gateway.context import get_context
from app.gateway.schema import schema


def create_app(runtime: ClientRuntime | None = None):
    @asynccontextmanager
    async def lifespan(application):
        application.state.runtime = runtime or ClientRuntime()
        if runtime is None:
            configure_logging()
        yield
        if runtime is None:
            application.state.runtime.dispose()

    application = FastAPI(title="ЛР7 — Инвестиционный портфель", lifespan=lifespan)
    development = runtime.settings.development if runtime else Settings().development
    application.include_router(
        GraphQLRouter(schema, context_getter=get_context, graphql_ide="graphiql" if development else None),
        prefix="/graphql",
    )

    @application.middleware("http")
    async def trace_request(request, call_next):
        started = time.monotonic()
        with execution_context(request.headers.get("X-Correlation-ID")) as correlation:
            logging.getLogger(__name__).info("http.start", extra={"method": request.method})
            try:
                response = await call_next(request)
                response.headers["X-Correlation-ID"] = correlation
                return response
            finally:
                logging.getLogger(__name__).info(
                    "http.end",
                    extra={
                        "method": request.method,
                        "duration_ms": round((time.monotonic() - started) * 1000, 2),
                    },
                )

    web = Path(__file__).resolve().parent.parent / "web"
    application.mount("/static", StaticFiles(directory=web), name="web-static")

    @application.get("/", include_in_schema=False)
    def web_app():
        return FileResponse(
            web / "index.html",
            headers={
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
            },
        )

    @application.get("/health")
    def health():
        return {"status": "ok"}

    return application


app = create_app()
