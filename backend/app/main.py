from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.agent.orchestrator import AgentOrchestrator
from app.agent.persistence import TaskDatabase
from app.api.router import api_router
from app.browser.executor import BrowserExecutor
from app.browser.runtime import BrowserRuntime
from app.browser.session import BrowserSessionManager
from app.core.config import settings
from app.core.security import SecurityAndTelemetryMiddleware
from app.core.telemetry import configure_structured_logging
from app.planner.service import GeminiPlannerService


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Manage startup and graceful shutdown of application services."""
    runtime = getattr(application.state, "browser_runtime", None) or BrowserRuntime()
    session_manager = (
        getattr(application.state, "browser_session_manager", None)
        or BrowserSessionManager(runtime=runtime)
    )
    executor = getattr(application.state, "browser_executor", None) or BrowserExecutor()
    planner_service = (
        getattr(application.state, "planner_service", None) or GeminiPlannerService()
    )
    task_db = (
        getattr(application.state, "task_db", None)
        or TaskDatabase(settings.resolved_db_path)
    )
    agent_orchestrator = (
        getattr(application.state, "agent_orchestrator", None)
        or AgentOrchestrator(
            db=task_db,
            planner_service=planner_service,
            browser_session_manager=session_manager,
            browser_executor=executor,
        )
    )

    application.state.browser_runtime = runtime
    application.state.browser_session_manager = session_manager
    application.state.browser_executor = executor
    application.state.planner_service = planner_service
    application.state.task_db = task_db
    application.state.agent_orchestrator = agent_orchestrator
    agent_orchestrator.reconcile_interrupted_tasks()

    try:
        yield
    finally:
        await agent_orchestrator.shutdown()
        await session_manager.close_all()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    configure_structured_logging(settings.log_format)
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    application.add_middleware(SecurityAndTelemetryMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    application.include_router(api_router)

    settings.resolved_screenshot_dir.mkdir(parents=True, exist_ok=True)
    application.mount(
        "/api/screenshots",
        StaticFiles(directory=str(settings.resolved_screenshot_dir)),
        name="screenshots",
    )
    return application


app = create_app()
