from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.database import get_db
from app.schemas.agent import (
    AgentInitRequest,
    AgentInitResponse,
    AgentConfigInput,
    AgentConfigSummary,
    AgentSummaryResponse,
)
from app.schemas.feed import FeedResponse
from app.db.models import Agent
from app.services import agent_service
from app.core.logging import setup_logging
from app.llm.base import LLMProvider
from app.llm.provider import get_llm_provider, PROVIDER_ENDPOINTS, PROVIDER_DEFAULT_MODELS
from app.services.persona_service import PersonaService
from app.runtime.agent_runtime import runtime_manager
from app.config import settings

logger = setup_logging()
router = APIRouter(prefix="/api/agent", tags=["agent"])


def get_persona_service(llm_provider: LLMProvider = Depends(get_llm_provider)) -> PersonaService:
    return PersonaService(llm_provider=llm_provider)


@router.get("/list", response_model=list[AgentSummaryResponse])
async def list_agents(db: AsyncSession = Depends(get_db)):
    """List recent agents so the user can switch across multiple agents."""
    return await agent_service.list_agents(db)


@router.post("/init", response_model=AgentInitResponse)
async def init_agent(
    request: AgentInitRequest,
    db: AsyncSession = Depends(get_db),
    persona_service: PersonaService = Depends(get_persona_service)
):
    try:
        agent_id = await agent_service.initialize_agent(db, request, persona_service)
        return AgentInitResponse(agentId=agent_id)
    except HTTPException:
        raise
    except Exception as e:
        if "No API key provided" in str(e):
            logger.warning(f"Configuration error during initialization: {e}")
            raise HTTPException(status_code=400, detail=str(e))
        logger.exception(f"Unexpected error during initialization: {e}")
        raise HTTPException(status_code=500, detail="Initialization failed")


@router.get("/feed", response_model=FeedResponse)
async def get_feed(agentId: str, db: AsyncSession = Depends(get_db)):
    return await agent_service.get_agent_feed(db, agentId)


@router.post("/{agent_id}/start")
async def start_agent(agent_id: str, db: AsyncSession = Depends(get_db)):
    agent = await db.get(Agent, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
        
    logger.info(f"[API] agent_start_requested agent_id={agent_id}")
    
    started = runtime_manager.start(agent_id)
    if not started:
        return {"status": "already_running"}
        
    agent.status = "ACTIVE"
    await db.commit()
    
    return {"status": "started"}


@router.post("/{agent_id}/stop")
async def stop_agent(agent_id: str, db: AsyncSession = Depends(get_db)):
    agent = await db.get(Agent, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
        
    logger.info(f"[API] agent_stop_requested agent_id={agent_id}")
    if agent_id in runtime_manager.active_tasks:
        await runtime_manager.stop_and_wait(agent_id)
        
    # Refresh agent from db after runtime wait
    agent = await db.get(Agent, agent_id)
    if agent:
        agent.status = "STOPPED"
        await db.commit()
        
    return {"status": "stopped"}


@router.get("/status")
async def get_agent_status(agentId: str, db: AsyncSession = Depends(get_db)):
    """
    Runtime observability dashboard for a specific agent.
    Returns state machine, budget, cadence, and cycle statistics.
    This endpoint is read-only and does not trigger any generation.
    """
    # Verify agent exists in DB
    status = runtime_manager.get_agent_status(agentId)
    db_state = await agent_service.get_debug_state(db, agentId)
    return {**status, **db_state}


@router.get("/debug/agent/{agent_id}/state")
async def get_agent_state(agent_id: str, db: AsyncSession = Depends(get_db)):
    return await agent_service.get_debug_state(db, agent_id)

@router.get("/{agent_id}/workspace")
async def get_agent_workspace_endpoint(agent_id: str, db: AsyncSession = Depends(get_db)):
    return await agent_service.get_agent_workspace(db, agent_id)


@router.patch("/{agent_id}/config", response_model=AgentConfigSummary)
async def update_agent_config_endpoint(
    agent_id: str,
    config: AgentConfigInput,
    db: AsyncSession = Depends(get_db),
):
    """Update an existing agent's LLM provider/model or conditional image mode."""
    return await agent_service.update_agent_config(db, agent_id, config)


@router.get("/config/providers")
async def get_provider_config():
    """
    Returns the current LLM provider configuration (for frontend display).
    Does not expose API keys.
    """
    return {
        "provider": settings.llm_provider,
        "model": settings.llm_model,
        "model_fast": settings.effective_fast_model,
        "fallback_provider": settings.llm_fallback_provider or None,
        "fallback_model": settings.llm_fallback_model or None,
        "search_provider": settings.search_provider,
        "image_generation_enabled": settings.image_generation_enabled,
        "image_generation_mode": settings.image_generation_mode,
        "image_provider": settings.image_provider if settings.image_generation_enabled else None,
        "supported_providers": list(PROVIDER_ENDPOINTS.keys()),
        "default_models": PROVIDER_DEFAULT_MODELS,
    }
