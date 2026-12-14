"""Application factory."""
import asyncio
import contextlib
import functools
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .config import Settings, get_settings
from .db import init_engine, session_scope
from .agent.registry import RunRegistry
from .agent.token_check import validate_subscription_token
from .agent.runs import RunManager, SdkDriver, mark_interrupted_runs
from .routers import admin_license, admin_users, auth, chat, files, kg, status, usage
from .services.files import cleanup, cleanup_loop
from .services.kg_resync import resync_loop
from .services.secrets_box import SecretsBox, install_log_redaction
from .services.bootstrap import ensure_superuser
from .spa import SecurityHeaders, mount_spa


def create_app(settings: Settings | None = None) -> FastAPI:
    logging.basicConfig(level=logging.INFO)
    install_log_redaction()
    settings = settings or get_settings()  # fails fast on missing secrets
    init_engine(settings.database_url)
    with session_scope() as db:  # refuses to start with no admin and no bootstrap credentials
        ensure_superuser(db, settings)
        mark_interrupted_runs(db)
        cleanup(db, settings)  # expired downloads and files of deleted conversations or users

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = []
        if settings.kg_resync_interval_seconds > 0:
            tasks.append(asyncio.create_task(
                resync_loop(app.state.secrets, settings.kg_resync_interval_seconds, app.state.kg_transport)
            ))
        if settings.file_cleanup_interval_seconds > 0:
            tasks.append(asyncio.create_task(cleanup_loop(settings, settings.file_cleanup_interval_seconds)))
        yield
        await app.state.run_manager.shutdown()
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="KG Agent Platform", lifespan=lifespan)
    app.state.settings = settings
    app.state.runs = RunRegistry()
    app.state.secrets = SecretsBox(settings)
    app.state.license_validator = functools.partial(validate_subscription_token, settings=settings)
    app.state.kg_transport = None  # tests inject an httpx MockTransport
    # tests replace run_manager.driver_factory with a fake SDK stream
    app.state.run_manager = RunManager(settings, app.state.runs, app.state.secrets, SdkDriver)
    if settings.e2e_stubs:
        from .e2e_stubs import stub_driver_factory, stub_validate_token

        logging.getLogger(__name__).warning(
            "E2E_STUBS is on: agent runs are scripted and subscription tokens are not validated. Never use this in production."
        )
        app.state.run_manager.driver_factory = stub_driver_factory
        app.state.license_validator = stub_validate_token

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(admin_users.router)
    app.include_router(admin_license.router)
    app.include_router(usage.router)
    app.include_router(status.router)
    app.include_router(kg.router)
    app.include_router(chat.router)
    app.include_router(files.router)
    app.add_middleware(SecurityHeaders)
    if settings.static_dir is not None:
        mount_spa(app, settings.static_dir)  # last: its catch-all must not shadow the API
    return app
