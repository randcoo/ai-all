from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.api.router import api_router
from app.core.config import API_KEY, CORS_ORIGINS, DATABASE_URL, GITHUB_POLL_ENABLED, WORKER_ENABLED
from app.modules.audit.errors import AuditError
from app.modules.audit.router import audit_error_handler
from app.modules.agent_runner.db import (
    init_db,
    recover_interrupted_publications,
    requeue_running_jobs,
)
from app.modules.agent_runner.polling import start_poller, stop_poller
from app.modules.agent_runner.final_findings import FinalFindingError
from app.modules.agent_runner.model_profiles import ModelProfileError
from app.modules.agent_runner.provider_execution import ProviderExecutionError
from app.modules.agent_runner.synthesis_service import SynthesisError
from app.modules.agent_runner.publication_contracts import PublicationError
from app.modules.agent_runner.prompt_templates import PromptTemplateError
from app.modules.agent_runner.remediation import RemediationError
from app.modules.agent_runner.review_queue import ReviewQueueError
from app.modules.agent_runner.skill_bundles import SkillBundleError
from app.modules.agent_runner.worker import start_workers, stop_workers
from app.modules.github_app.errors import GitHubAppError
from app.modules.provider_credentials.errors import CredentialError
from app.modules.settings.errors import SettingsError


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    if not API_KEY:
        raise RuntimeError("API_KEY must be set")
    legacy_sqlite = not DATABASE_URL
    if legacy_sqlite:
        init_db()
        requeue_running_jobs()
        recover_interrupted_publications()
    workers = start_workers() if legacy_sqlite and WORKER_ENABLED else None
    poller = start_poller() if legacy_sqlite and GITHUB_POLL_ENABLED else None
    try:
        yield
    finally:
        if poller:
            stop_poller(*poller)
        if workers:
            stop_workers(*workers)


app = FastAPI(
    title="Nexa Intelligent Assistant Platform",
    version="0.3.0",
    description=(
        "Modular Python backend for intelligent assistant modules. "
        "Swagger UI is available at /docs."
    ),
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
def request_validation_error_handler(_: Request, _exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={
            "type": "urn:nexa:problem:request.invalid",
            "title": "Request validation failed",
            "status": 422,
            "code": "request.invalid",
            "detail": "Request headers or body are invalid",
        },
        media_type="application/problem+json",
    )


app.add_exception_handler(AuditError, audit_error_handler)


@app.exception_handler(SettingsError)
def settings_error_handler(_: Request, exc: SettingsError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(CredentialError)
def credential_error_handler(_: Request, exc: CredentialError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(ModelProfileError)
def model_profile_error_handler(_: Request, exc: ModelProfileError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(ProviderExecutionError)
def provider_execution_error_handler(_: Request, exc: ProviderExecutionError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(PublicationError)
def publication_error_handler(_: Request, exc: PublicationError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(SynthesisError)
def synthesis_error_handler(_: Request, exc: SynthesisError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(FinalFindingError)
def final_finding_error_handler(_: Request, exc: FinalFindingError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(PromptTemplateError)
def prompt_template_error_handler(_: Request, exc: PromptTemplateError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(SkillBundleError)
def skill_bundle_error_handler(_: Request, exc: SkillBundleError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(ReviewQueueError)
def review_queue_error_handler(_: Request, exc: ReviewQueueError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(RemediationError)
def remediation_error_handler(_: Request, exc: RemediationError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")


@app.exception_handler(GitHubAppError)
def github_app_error_handler(_: Request, exc: GitHubAppError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content=exc.problem(), media_type="application/problem+json")

app.include_router(api_router)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/console")


@app.get("/healthz", tags=["platform"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


_static_dir = Path(__file__).with_name("static")
if _static_dir.exists():
    app.mount(
        "/console",
        StaticFiles(directory=_static_dir, html=True),
        name="console",
    )
