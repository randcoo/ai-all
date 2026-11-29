from fastapi import APIRouter

from app.modules.agent_runner.router import router as agent_runner_router
from app.modules.settings.router import router as settings_router

api_router = APIRouter()
api_router.include_router(agent_runner_router)
api_router.include_router(settings_router)
