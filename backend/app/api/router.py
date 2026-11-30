from fastapi import APIRouter

from app.api.routes.agent import router as agent_router
from app.api.routes.browser import router as browser_router
from app.api.routes.health import router as health_router
from app.api.routes.planner import router as planner_router

api_router = APIRouter(prefix="/api")
api_router.include_router(health_router)
api_router.include_router(browser_router)
api_router.include_router(planner_router)
api_router.include_router(agent_router)
