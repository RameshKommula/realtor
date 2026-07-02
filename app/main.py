"""FastAPI application entrypoint."""
from __future__ import annotations

import asyncio
import contextlib
from datetime import datetime, timezone

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config
from . import seed as seed_module
from .routers import (
    assistant_router, automation_router, campaigns, config_router, connections,
    customers, dashboard, documents, interactions, openhouse, properties, public,
    sellers, social, tasks, templates_router, webhooks, workflows,
)
from .integrations import inbound_email
from .services import workflow_engine
from .web import templates


async def _scheduler_loop() -> None:
    """Every minute: run due scheduled workflows and poll inbound email."""
    while True:
        try:
            now = datetime.now(timezone.utc)
            for wf in workflow_engine.due_workflows(now):
                workflow_engine.run_workflow(wf["id"])
            if inbound_email.enabled():
                await asyncio.to_thread(inbound_email.poll)
        except Exception:  # noqa: BLE001 — never let the loop die
            pass
        await asyncio.sleep(60)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    seed_module.seed()
    task = asyncio.create_task(_scheduler_loop())
    yield
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


app = FastAPI(title="Real Estate Agent Assistant", lifespan=lifespan)
app.add_middleware(
    SessionMiddleware, secret_key=config.APP_SECRET,
    https_only=False, same_site="lax",  # set https_only=True behind TLS in prod
)
app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")

# Property photo uploads — served statically for galleries/slideshows.
_UPLOADS = config.BASE_DIR / "data" / "uploads"
_UPLOADS.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(_UPLOADS)), name="uploads")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    # HSTS only meaningful over HTTPS; harmless to advertise for prod TLS.
    response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

for module in (
    dashboard, properties, customers, sellers, interactions, openhouse,
    documents, templates_router, tasks, assistant_router, workflows,
    config_router, automation_router, connections, campaigns, social,
    webhooks, public,
):
    app.include_router(module.router)


@app.exception_handler(404)
async def not_found(request: Request, exc):  # noqa: ANN001
    return HTMLResponse(
        templates.render("404.html", request, {}), status_code=404
    )
