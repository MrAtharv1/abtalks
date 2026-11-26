import json
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from pydantic import BaseModel

from app.llm.provider import UnifiedLLMProvider, _smart_truncate, get_llm_provider_for_config
from app.editorial.author import AuthorService
from app.db.models import Agent, PersonaProfile, ResearchThread, ResearchQuestion, Belief, EditorialCandidate
from app.schemas.editorial import GeneratedPost, GeneratedEditorialRationale


class SampleSchema(BaseModel):
    answer: str


def test_smart_truncate_preserves_tail_instructions():
    prompt = "HEADER " + ("x" * 5000) + "\nIMPORTANT: Valid Source IDs: id-1, id-2"
    truncated = _smart_truncate(prompt, 500)
    assert len(truncated) <= 500
    assert "HEADER" in truncated
    assert "Valid Source IDs: id-1, id-2" in truncated


@pytest.mark.asyncio
async def test_unified_provider_anthropic_payload_and_fences():
    provider = UnifiedLLMProvider(
        provider="anthropic",
        api_key="test-ant-key",
        model="claude-3-5-sonnet-latest",
    )

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "content": [{"type": "text", "text": '```json\n{"answer": "verified"}\n```'}],
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }

    with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response) as mock_post:
        res = await provider.generate_structured("Hello", SampleSchema)

    assert res.answer == "verified"
    args, kwargs = mock_post.call_args
    assert args[0] == "https://api.anthropic.com/v1/messages"
    assert kwargs["headers"]["x-api-key"] == "test-ant-key"
    assert "response_format" not in kwargs["json"]


@pytest.mark.asyncio
async def test_conditional_image_only_generated_when_required(db_session):
    persona = PersonaProfile(id="p1", name="Ada", domain="AI", voice_style="Crisp")
    agent = Agent(id="a1", status="ACTIVE", persona_id="p1", image_mode="auto")
    thread = ResearchThread(id="t1", agent_id="a1", title="T", description="D", status="ACTIVE", priority=0.8)
    question = ResearchQuestion(id="q1", thread_id="t1", question="Q?", status="OPEN", importance=0.8, confidence=0.5)
    belief = Belief(id="b1", agent_id="a1", thread_id="t1", statement="Systems need schema checks.", confidence=0.8, importance=0.8, status="ACTIVE")
    db_session.add_all([persona, agent, thread, question, belief])
    await db_session.commit()

    # Case 1: requires_image=False -> image_url stays None
    cand1 = EditorialCandidate(
        id="c1", agent_id="a1", belief_id="b1", question_id="q1",
        headline="H1", summary="S1", editorial_significance=0.8, novelty_score=0.9,
        relevance_score=0.9, evidence_strength=0.8, persona_fit_score=0.8,
        timeliness_score=0.9, continuity_score=0.5, competition_score=0.8, status="SELECTED",
    )
    db_session.add(cand1)
    await db_session.commit()

    mock_llm_no_img = AsyncMock()
    mock_llm_no_img.generate_structured = AsyncMock(return_value=GeneratedPost(
        text="A comprehensive analytical paragraph examining schema boundaries across agent loops with verified claims and measured uncertainty. " * 2,
        editorial_angle="Analytical",
        fact_claims=["Claim 1"],
        interpretation="Interp",
        uncertainty_level="Low",
        rationale=GeneratedEditorialRationale(
            why_selected="w1", why_now="w2", why_not_alternatives="w3",
            memory_used="w4", belief_change="w5", evidence_basis="w6",
        ),
        source_ids=[],
        requires_image=False,
        image_prompt=None,
    ))
    post1 = await AuthorService(db_session, mock_llm_no_img).generate_post_with_gate(cand1, [], set())
    assert post1 is not None
    assert post1.image_url is None

    # Case 2: requires_image=True -> image_url populated
    cand2 = EditorialCandidate(
        id="c2", agent_id="a1", belief_id="b1", question_id="q1",
        headline="H2", summary="S2", editorial_significance=0.9, novelty_score=0.9,
        relevance_score=0.9, evidence_strength=0.8, persona_fit_score=0.8,
        timeliness_score=0.9, continuity_score=0.5, competition_score=0.9, status="SELECTED",
    )
    db_session.add(cand2)
    await db_session.commit()

    mock_llm_with_img = AsyncMock()
    mock_llm_with_img.generate_structured = AsyncMock(return_value=GeneratedPost(
        text="Architectural blueprint analysis of sandboxed hypervisor isolation and typed schema gates for tool-calling agents. " * 2,
        editorial_angle="Systems",
        fact_claims=["Claim 2"],
        interpretation="Interp 2",
        uncertainty_level="Low",
        rationale=GeneratedEditorialRationale(
            why_selected="w1", why_now="w2", why_not_alternatives="w3",
            memory_used="w4", belief_change="w5", evidence_basis="w6",
        ),
        source_ids=[],
        requires_image=True,
        image_prompt="Minimalist schematic showing hypervisor isolation layer between LLM and tool execution",
    ))
    post2 = await AuthorService(db_session, mock_llm_with_img).generate_post_with_gate(cand2, [], set())
    assert post2 is not None
    assert post2.image_url is not None
    assert "image.pollinations.ai" in post2.image_url


@pytest.mark.asyncio
async def test_multi_agent_list_and_config_endpoints(client):
    res = await client.post("/api/agent/init", json={
        "persona": {"name": "Researcher One", "domain": "Robotics"},
        "config": {"llm_provider": "gemini", "llm_model": "gemini-2.5-flash", "image_mode": "auto"},
    })
    assert res.status_code == 200
    agent_id = res.json()["agentId"]

    list_res = await client.get("/api/agent/list")
    assert list_res.status_code == 200
    items = list_res.json()
    assert any(a["id"] == agent_id and a["llm_provider"] == "gemini" for a in items)

    patch_res = await client.patch(f"/api/agent/{agent_id}/config", json={
        "llm_provider": "openai",
        "llm_model": "gpt-4o",
        "image_mode": "off",
    })
    assert patch_res.status_code == 200
    cfg = patch_res.json()
    assert cfg["llm_provider"] == "openai"
    assert cfg["llm_model"] == "gpt-4o"
    assert cfg["image_mode"] == "off"
    assert cfg["has_custom_api_key"] is False

    prov_res = await client.get("/api/agent/config/providers")
    assert prov_res.status_code == 200
    assert "anthropic" in prov_res.json()["supported_providers"]
    assert "gemini" in prov_res.json()["supported_providers"]
