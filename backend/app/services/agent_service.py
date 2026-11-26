import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import desc
from app.db.models import Agent, PersonaProfile, Post, ResearchThread, ResearchQuestion, Source, Evidence
from app.schemas.agent import (
    AgentInitRequest,
    AgentConfigInput,
    AgentConfigSummary,
    AgentSummaryResponse,
    PersonaInput,
    WorkspaceResponse,
    ThreadResponse,
    QuestionResponse,
    SourceResponse,
    EvidenceResponse,
    BeliefResponse,
)
from app.schemas.feed import FeedResponse, PostResponse
from app.services.persona_service import PersonaService
from app.llm.provider import get_llm_provider_for_config, FakeLLMProvider
from app.config import settings
from fastapi import HTTPException
import logging

logger = logging.getLogger("thread")

# Imported lazily inside initialize_agent to avoid circular imports at module load
def _get_runtime_manager():
    from app.runtime.agent_runtime import runtime_manager
    return runtime_manager

async def initialize_agent(db: AsyncSession, request: AgentInitRequest, persona_service: PersonaService) -> str:
    logger.info("initialization_started")
    agent_id = str(uuid.uuid4())
    persona_id = str(uuid.uuid4())
    cfg = request.config

    effective_persona_service = persona_service
    is_test_fake = isinstance(persona_service.llm, FakeLLMProvider) or settings.llm_provider == "fake"
    if cfg and (cfg.llm_provider or cfg.llm_model or cfg.llm_api_key or cfg.llm_base_url) and not is_test_fake:
        custom_llm = get_llm_provider_for_config(
            provider=cfg.llm_provider,
            model=cfg.llm_model,
            model_fast=cfg.llm_model_fast,
            api_key=cfg.llm_api_key,
            base_url=cfg.llm_base_url,
            fast=False,
        )
        effective_persona_service = PersonaService(llm_provider=custom_llm)
    
    # Generate persona using LLM before modifying the database
    # This might raise an exception which will bubble up and be caught by the router
    generated_persona = await effective_persona_service.initialize_persona(
        name=request.persona.name,
        domain=request.persona.domain
    )

    # If successful, begin transactional persist
    try:
        new_persona = PersonaProfile(
            id=persona_id,
            name=request.persona.name,
            domain=request.persona.domain,
            voice_style=generated_persona.voice_style,
            technicality=generated_persona.technicality,
            skepticism=generated_persona.skepticism,
            formality=generated_persona.formality,
            preferred_content_types=generated_persona.preferred_content_types,
            avoided_content_types=generated_persona.avoided_content_types,
            editorial_principles=generated_persona.editorial_principles,
            evidence_preferences=generated_persona.evidence_preferences
        )
        db.add(new_persona)
        
        new_agent = Agent(
            id=agent_id,
            status="ACTIVE",   # ACTIVE from birth — runtime starts after commit
            persona_id=persona_id,
            llm_provider=cfg.llm_provider.lower() if cfg and cfg.llm_provider else None,
            llm_model=cfg.llm_model if cfg and cfg.llm_model else None,
            llm_model_fast=cfg.llm_model_fast if cfg and cfg.llm_model_fast else None,
            llm_base_url=cfg.llm_base_url if cfg and cfg.llm_base_url else None,
            llm_api_key=cfg.llm_api_key if cfg and cfg.llm_api_key else None,
            image_mode=(cfg.image_mode or "auto").lower() if cfg else "auto",
        )
        db.add(new_agent)

        for thread_data in generated_persona.research_threads:
            thread_id = str(uuid.uuid4())
            new_thread = ResearchThread(
                id=thread_id,
                agent_id=agent_id,
                title=thread_data.title,
                description=thread_data.description,
                priority=thread_data.priority,
                status="ACTIVE"
            )
            db.add(new_thread)
            
            for q_data in thread_data.questions:
                new_q = ResearchQuestion(
                    id=str(uuid.uuid4()),
                    thread_id=thread_id,
                    question=q_data.question,
                    importance=q_data.importance,
                    confidence=q_data.confidence,
                    status="OPEN"
                )
                db.add(new_q)

        logger.info("initialization_persisted")
        await db.commit()
        logger.info("initialization_completed")

        # Start the autonomous runtime AFTER the commit succeeds.
        # Uses RuntimeManager.start() which is idempotent — calling it again
        # for the same agent_id is a safe no-op (returns False, logs warning).
        _get_runtime_manager().start(agent_id)
        logger.info(f"initialization_runtime_started agent_id={agent_id}")

        return agent_id
        
    except Exception as e:
        await db.rollback()
        logger.error(f"Failed to persist initialization transaction: {e}")
        raise HTTPException(status_code=500, detail="Internal initialization error")

async def get_agent_feed(db: AsyncSession, agent_id: str) -> FeedResponse:
    from app.db.models import EditorialCandidate
    
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
        
    posts_result = await db.execute(
        select(Post)
        .where(Post.agent_id == agent_id)
        .order_by(desc(Post.created_at))
        .limit(50)
    )
    posts = posts_result.scalars().all()
    
    candidates_result = await db.execute(
        select(EditorialCandidate)
        .where(EditorialCandidate.agent_id == agent_id)
        .where(EditorialCandidate.status.in_(["PENDING", "SELECTED", "FAILED"]))
        .order_by(desc(EditorialCandidate.created_at))
        .limit(20)
    )
    candidates = candidates_result.scalars().all()
    
    feed_items = []
    
    for post in posts:
        feed_items.append(
            PostResponse(
                id=post.id, 
                createdAt=post.created_at,
                text=post.text,
                rationale=post.rationale,
                sources=post.sources or [],
                status="PUBLISHED",
                is_candidate=False,
                image_url=getattr(post, 'image_url', None),
            )
        )
        
    for cand in candidates:
        # Generate a placeholder text from headline and summary for the candidate
        cand_text = f"**{cand.headline}**\n\n{cand.summary}"
        feed_items.append(
            PostResponse(
                id=cand.id,
                createdAt=cand.created_at,
                text=cand_text,
                rationale=f"Candidate generated with {cand.editorial_significance:.2f} significance.",
                sources=[],
                status=cand.status,
                is_candidate=True
            )
        )
        
    # Sort the combined items by createdAt descending
    feed_items.sort(key=lambda x: x.createdAt, reverse=True)
    
    return FeedResponse(posts=feed_items)

async def get_debug_state(db: AsyncSession, agent_id: str) -> dict:
    from app.db.models import Belief, Post, AgentCycle, Evidence
    from sqlalchemy import func
    
    result = await db.execute(select(Agent).where(Agent.id == agent_id))
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
        
    beliefs_count = await db.execute(select(func.count(Belief.id)).where(Belief.agent_id == agent_id))
    posts_count = await db.execute(select(func.count(Post.id)).where(Post.agent_id == agent_id))
    cycles_count = await db.execute(select(func.count(AgentCycle.id)).where(AgentCycle.agent_id == agent_id))
    
    return {
        "status": agent.status,
        "runtime_status": agent.runtime_status,
        "beliefs_count": beliefs_count.scalar() or 0,
        "posts_count": posts_count.scalar() or 0,
        "cycles_count": cycles_count.scalar() or 0
    }
async def list_agents(db: AsyncSession) -> list[AgentSummaryResponse]:
    from sqlalchemy.orm import selectinload
    res = await db.execute(
        select(Agent).options(selectinload(Agent.persona)).order_by(desc(Agent.created_at)).limit(25)
    )
    agents = res.scalars().all()
    summaries = []
    for a in agents:
        if not a.persona:
            continue
        summaries.append(
            AgentSummaryResponse(
                id=a.id,
                status=a.status,
                runtime_status=a.runtime_status,
                created_at=a.created_at,
                persona=PersonaInput(name=a.persona.name, domain=a.persona.domain),
                llm_provider=a.llm_provider or settings.llm_provider,
                llm_model=a.llm_model or settings.llm_model,
                image_mode=a.image_mode or settings.image_generation_mode or "auto",
                total_posts=a.total_posts or 0,
                total_cycles=a.total_cycles or 0,
            )
        )
    return summaries


async def update_agent_config(db: AsyncSession, agent_id: str, cfg: AgentConfigInput) -> AgentConfigSummary:
    agent = await db.get(Agent, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    if "llm_provider" in cfg.model_fields_set:
        agent.llm_provider = cfg.llm_provider.lower() if cfg.llm_provider else None
    if "llm_model" in cfg.model_fields_set:
        agent.llm_model = cfg.llm_model or None
    if "llm_model_fast" in cfg.model_fields_set:
        agent.llm_model_fast = cfg.llm_model_fast or None
    if "llm_base_url" in cfg.model_fields_set:
        agent.llm_base_url = cfg.llm_base_url or None
    if "llm_api_key" in cfg.model_fields_set and cfg.llm_api_key is not None:
        # Empty string clears the custom key override; non-empty updates it
        agent.llm_api_key = cfg.llm_api_key or None
    if "image_mode" in cfg.model_fields_set and cfg.image_mode:
        agent.image_mode = cfg.image_mode.lower()

    await db.commit()
    await db.refresh(agent)

    return AgentConfigSummary(
        llm_provider=agent.llm_provider or settings.llm_provider,
        llm_model=agent.llm_model or settings.llm_model,
        llm_model_fast=agent.llm_model_fast or settings.effective_fast_model,
        llm_base_url=agent.llm_base_url,
        has_custom_api_key=bool(agent.llm_api_key),
        image_mode=agent.image_mode or settings.image_generation_mode or "auto",
    )


async def get_agent_workspace(db: AsyncSession, agent_id: str) -> WorkspaceResponse:
    from sqlalchemy.orm import selectinload
    result = await db.execute(
        select(Agent)
        .options(
            selectinload(Agent.persona),
            selectinload(Agent.research_threads).selectinload(ResearchThread.questions).selectinload(ResearchQuestion.evidence).selectinload(Evidence.source),
            selectinload(Agent.research_threads).selectinload(ResearchThread.beliefs),
        )
        .where(Agent.id == agent_id)
    )
    agent = result.scalar_one_or_none()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")
        
    # Get recent sources directly to limit count
    sources_res = await db.execute(select(Source).order_by(desc(Source.retrieved_at)).limit(50))
    sources = sources_res.scalars().all()
    
    threads_resp = []
    for thread in agent.research_threads:
        questions_resp = []
        for q in thread.questions:
            evidence_resp = []
            for ev in q.evidence:
                evidence_resp.append(EvidenceResponse(
                    id=ev.id, claim=ev.claim, evidence_text=ev.evidence_text,
                    relevance_score=ev.relevance_score, source_quality_score=ev.source_quality_score,
                    confidence=ev.confidence, polarity=ev.polarity, source_url=ev.source.url if ev.source else None
                ))
            questions_resp.append(QuestionResponse(
                id=q.id, question=q.question, status=q.status,
                importance=q.importance, confidence=q.confidence, evidence=evidence_resp
            ))
            
        beliefs_resp = []
        for b in thread.beliefs:
            beliefs_resp.append(BeliefResponse(
                id=b.id, statement=b.statement, confidence=b.confidence,
                importance=b.importance, status=b.status
            ))
            
        threads_resp.append(ThreadResponse(
            id=thread.id, title=thread.title, description=thread.description,
            status=thread.status, priority=thread.priority,
            questions=questions_resp, beliefs=beliefs_resp
        ))
        
    sources_resp = [
        SourceResponse(id=s.id, url=s.url, title=s.title, domain=s.domain, retrieved_at=s.retrieved_at)
        for s in sources
    ]
    
    return WorkspaceResponse(
        agent_id=agent.id,
        status=agent.status,
        persona=PersonaInput(name=agent.persona.name, domain=agent.persona.domain),
        runtime_config=AgentConfigSummary(
            llm_provider=agent.llm_provider or settings.llm_provider,
            llm_model=agent.llm_model or settings.llm_model,
            llm_model_fast=agent.llm_model_fast or settings.effective_fast_model,
            llm_base_url=agent.llm_base_url,
            has_custom_api_key=bool(agent.llm_api_key),
            image_mode=agent.image_mode or settings.image_generation_mode or "auto",
        ),
        threads=threads_resp,
        sources=sources_resp
    )
