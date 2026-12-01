from fastapi import APIRouter

from app.modules.audit.router import router as audit_router
from app.modules.agent_runner.final_finding_publication_router import router as final_finding_publication_router
from app.modules.agent_runner.model_profile_router import router as model_profile_router
from app.modules.agent_runner.prompt_template_router import router as prompt_template_router
from app.modules.agent_runner.provider_execution_router import router as provider_execution_router
from app.modules.agent_runner.remediation_router import router as remediation_router
from app.modules.agent_runner.review_queue_router import router as review_queue_router
from app.modules.agent_runner.router import router as agent_runner_router
from app.modules.agent_runner.synthesis_router import router as synthesis_router
from app.modules.agent_runner.skill_bundle_router import router as skill_bundle_router
from app.modules.github_app.router import router as github_app_router
from app.modules.provider_credentials.router import router as provider_credentials_router
from app.modules.settings.router import router as settings_router

api_router = APIRouter()
api_router.include_router(audit_router)
api_router.include_router(review_queue_router)
api_router.include_router(remediation_router)
api_router.include_router(agent_runner_router)
api_router.include_router(final_finding_publication_router)
api_router.include_router(synthesis_router)
api_router.include_router(provider_execution_router)
api_router.include_router(model_profile_router)
api_router.include_router(prompt_template_router)
api_router.include_router(skill_bundle_router)
api_router.include_router(github_app_router)
api_router.include_router(settings_router)
api_router.include_router(provider_credentials_router)
