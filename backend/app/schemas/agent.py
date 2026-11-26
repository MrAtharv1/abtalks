from pydantic import BaseModel, Field
from datetime import datetime
from typing import List, Optional


class PersonaInput(BaseModel):
    name: str = Field(..., description="The name of the persona")
    domain: str = Field(..., description="The domain of expertise")


class AgentConfigInput(BaseModel):
    llm_provider: Optional[str] = Field(default=None, description="LLM provider: groq, openai, gemini, anthropic, openrouter, together, ollama, custom")
    llm_model: Optional[str] = Field(default=None, description="Primary model ID")
    llm_model_fast: Optional[str] = Field(default=None, description="Fast model ID for query/evidence extraction")
    llm_base_url: Optional[str] = Field(default=None, description="Custom OpenAI-compatible chat completions endpoint URL")
    llm_api_key: Optional[str] = Field(default=None, description="Optional agent-specific API key override")
    image_mode: Optional[str] = Field(default="auto", description="Image generation mode: auto (only if required), always, off")


class AgentConfigSummary(BaseModel):
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_model_fast: Optional[str] = None
    llm_base_url: Optional[str] = None
    has_custom_api_key: bool = False
    image_mode: str = "auto"


class AgentInitRequest(BaseModel):
    persona: PersonaInput
    config: Optional[AgentConfigInput] = None


class AgentInitResponse(BaseModel):
    agentId: str


class AgentSummaryResponse(BaseModel):
    id: str
    status: str
    runtime_status: str
    created_at: datetime
    persona: PersonaInput
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    image_mode: str = "auto"
    total_posts: int = 0
    total_cycles: int = 0


class AgentResponse(BaseModel):
    id: str
    status: str
    created_at: datetime
    persona: PersonaInput

    model_config = {"from_attributes": True}


class BeliefResponse(BaseModel):
    id: str
    statement: str
    confidence: float
    importance: float
    status: str
    model_config = {"from_attributes": True}


class EvidenceResponse(BaseModel):
    id: str
    claim: str
    evidence_text: str
    relevance_score: float
    source_quality_score: float
    confidence: float
    polarity: str
    source_url: Optional[str] = None
    model_config = {"from_attributes": True}


class SourceResponse(BaseModel):
    id: str
    url: str
    title: Optional[str]
    domain: Optional[str]
    retrieved_at: datetime
    model_config = {"from_attributes": True}


class QuestionResponse(BaseModel):
    id: str
    question: str
    status: str
    importance: float
    confidence: float
    evidence: List[EvidenceResponse] = []
    model_config = {"from_attributes": True}


class ThreadResponse(BaseModel):
    id: str
    title: str
    description: str
    status: str
    priority: float
    questions: List[QuestionResponse] = []
    beliefs: List[BeliefResponse] = []
    model_config = {"from_attributes": True}


class WorkspaceResponse(BaseModel):
    agent_id: str
    status: str
    persona: PersonaInput
    runtime_config: Optional[AgentConfigSummary] = None
    threads: List[ThreadResponse] = []
    sources: List[SourceResponse] = []
