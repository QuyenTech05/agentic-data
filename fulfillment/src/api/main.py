from contextlib import asynccontextmanager
from uuid import uuid4

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text

from api import auth, chat, documents, overtime
from api.auth import Database
from api.settings import Settings
from tools.database import audit, database
from tools.mcp_client import MCPClient
from tools.schema_cache import SchemaCache
from tools.storage import Storage


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            app.state.mcp.close()

    app = FastAPI(title="Agentic Data", lifespan=lifespan)
    app.state.mcp = MCPClient()
    app.state.settings = settings
    app.state.schema_cache = (
        SchemaCache(settings.schema_cache_ttl_seconds, settings.schema_cache_capacity)
        if settings.schema_cache_ttl_seconds else None
    )
    app.state.database = database(settings)
    app.state.storage = (
        Storage(settings) if settings.s3_access_key and settings.s3_secret_key else None
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request.state.request_id = uuid4()
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and (
            request.headers.get("origin", settings.app_origin) != settings.app_origin
            or request.headers.get("x-agentic-request") != "1"
        ):
            response = JSONResponse({"detail": "invalid_origin"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["X-Request-ID"] = str(request.state.request_id)
        response.headers["Cache-Control"] = (
            "no-store, no-transform"
            if response.headers.get("Content-Type", "").startswith("text/event-stream")
            else "no-store"
        )
        return response

    @app.exception_handler(RequestValidationError)
    def invalid_request(request, exc):
        # Body validation can reject an export before its route is called.
        # Retain only the session identity and request ID, never the rejected input.
        if request.scope.get("endpoint") is overtime.create_export:
            with app.state.database.begin() as session:
                audit(
                    session,
                    request.state.request_id,
                    getattr(request.state, "actor", None),
                    "create_export",
                    "deny",
                    reason="invalid_request",
                )
        return JSONResponse({"detail": "invalid_request"}, status_code=422)

    @app.get("/api/v1/health")
    def health(db: Database):
        db.execute(text("SELECT 1"))
        return {"status": "ok"}

    app.add_exception_handler(BotoCoreError, documents.storage_error)
    app.add_exception_handler(ClientError, documents.storage_error)
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(chat.router, prefix="/api/v1")
    app.include_router(documents.router, prefix="/api/v1")
    app.include_router(overtime.router, prefix="/api/v1")
    return app


app = create_app()
