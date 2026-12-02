from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import auth as auth_api
from app.api import documents as documents_api
from app.api import invites as invites_api
from app.config import DEFAULT_SECRET_KEY, Settings, get_settings
from app.ratelimit import AuthLimits
from app.storage import Storage, get_storage  # noqa: F401  (get_storage — зависимость, переопределяется в тестах)
from app.workers import PdfWorkers, WorkerUnavailable


def get_workers(request: Request) -> PdfWorkers:
    return request.app.state.workers


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    if settings.cookie_secure and settings.secret_key == DEFAULT_SECRET_KEY:
        raise RuntimeError(
            "SECRET_KEY has the insecure default value; set a strong SECRET_KEY "
            "(or COOKIE_SECURE=false for local development)"
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.workers = PdfWorkers(settings.pdf_workers, settings.pdf_task_timeout_seconds)
        try:
            yield
        finally:
            app.state.workers.shutdown()

    app = FastAPI(title="pdf-editor", lifespan=lifespan)
    app.state.settings = settings
    app.state.auth_limits = AuthLimits()

    @app.exception_handler(WorkerUnavailable)
    async def worker_unavailable(request: Request, exc: WorkerUnavailable) -> JSONResponse:
        return JSONResponse({"detail": {"code": exc.code}}, status_code=503)

    app.include_router(auth_api.router)
    app.include_router(invites_api.router)
    app.include_router(documents_api.router)
    return app
