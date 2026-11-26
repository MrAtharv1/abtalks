"""
LLM Provider implementations for THREAD.

Supports multiple providers via a unified OpenAI-compatible interface + Anthropic Messages API:
  - Groq           (default, fast inference)
  - OpenAI         (GPT-4o, GPT-4o-mini, etc.)
  - Google Gemini  (via OpenAI-compatible endpoint)
  - Anthropic      (Claude Messages API)
  - OpenRouter     (unified gateway to 100+ models)
  - Together AI    (open-source model hosting)
  - Ollama         (local open-source models)
  - HuggingFace    (fallback or primary provider)
  - Custom         (any OpenAI-compatible endpoint via base_url)

Provider hierarchy:
  get_llm_provider()                  -> configured primary provider (+ optional fallback)
  get_fast_llm_provider()             -> configured fast model (+ optional fallback)
  get_llm_provider_for_config(...)    -> per-agent provider/model/key/base_url override

Rate-limit handling:
  TPM (tokens per minute): bounded retry with retry-after backoff, max 2 retries
  TPD (tokens per day):    raises ProviderQuotaExhausted immediately, no retry
  Fallback:                WithFallbackLLMProvider catches ProviderQuotaExhausted
                           from primary and delegates to fallback provider
"""
import asyncio
import json
import logging
import re
from typing import Type, TypeVar

from pydantic import BaseModel

from app.llm.base import LLMProvider
from app.config import settings
from app.llm.limiter import global_limiter, get_provider_limiter

logger = logging.getLogger("thread")

T = TypeVar('T', bound=BaseModel)


# ---------------------------------------------------------------------------
# Provider registry — maps provider name to default base URL & recommended model
# ---------------------------------------------------------------------------
PROVIDER_ENDPOINTS = {
    "groq":       "https://api.groq.com/openai/v1/chat/completions",
    "openai":     "https://api.openai.com/v1/chat/completions",
    "gemini":     "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
    "anthropic":  "https://api.anthropic.com/v1/messages",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
    "together":   "https://api.together.xyz/v1/chat/completions",
    "ollama":     "http://localhost:11434/v1/chat/completions",
    "huggingface": "https://router.huggingface.co/v1/chat/completions",
}

PROVIDER_DEFAULT_MODELS = {
    "groq":        "llama-3.3-70b-versatile",
    "openai":      "gpt-4o-mini",
    "gemini":      "gemini-2.5-flash",
    "anthropic":   "claude-3-5-sonnet-latest",
    "openrouter":  "openai/gpt-4o-mini",
    "together":    "meta-llama/Llama-3.3-70B-Instruct-Turbo",
    "ollama":      "llama3.1",
    "huggingface": "Qwen/Qwen2.5-72B-Instruct",
}

PROVIDER_PROMPT_LIMITS = {
    "groq":        3500,
    "openai":      12000,
    "gemini":      20000,
    "anthropic":   20000,
    "openrouter":  12000,
    "together":    8000,
    "ollama":      8000,
    "huggingface": 4000,
    "custom":      8000,
}


class ProviderQuotaExhausted(Exception):
    """
    Raised when a provider has exhausted its daily quota (TPD limit).
    Should NOT be retried against the same provider/model.
    """
    pass


def _parse_retry_after_seconds(error_message: str) -> float:
    """
    Extract the retry-after seconds from a 429 error message.
    Examples: "Please try again in 5.215s", "Please try again in 13m49.44s"
    Returns 0.0 if not parseable (caller handles default).
    """
    match = re.search(r'try again in (?:(\d+)m)?(\d+(?:\.\d+)?)s', error_message)
    if match:
        minutes = float(match.group(1) or 0)
        seconds = float(match.group(2) or 0)
        return minutes * 60 + seconds
    return 0.0


def _classify_429(response_text: str) -> str:
    """
    Classify a 429 as 'tpm' or 'tpd'.
    Returns 'tpd' if the error mentions 'tokens per day', else 'tpm'.
    """
    try:
        error_body = json.loads(response_text)
        message = error_body.get("error", {}).get("message", "").lower()
    except Exception:
        message = response_text.lower()

    if "tokens per day" in message or "per day" in message or "tpd" in message:
        return "tpd"
    return "tpm"


def _resolve_endpoint(provider: str, base_url_override: str = "") -> str:
    """Resolve the API endpoint for a given provider."""
    if base_url_override:
        return base_url_override
    return PROVIDER_ENDPOINTS.get(provider, PROVIDER_ENDPOINTS["groq"])


def _smart_truncate(prompt: str, max_len: int) -> str:
    """
    Truncate oversized prompts while preserving BOTH leading context and
    trailing instructions (e.g. Valid Source IDs, IMPORTANT constraints).
    """
    if len(prompt) <= max_len:
        return prompt
    head_len = (max_len * 2) // 3
    tail_len = max_len - head_len - 34
    if tail_len <= 100:
        return prompt[:max_len]
    return f"{prompt[:head_len]}\n\n...[content truncated]...\n\n{prompt[-tail_len:]}"


class UnifiedLLMProvider:
    """
    Unified LLM provider supporting Groq, OpenAI, Gemini, Anthropic,
    OpenRouter, Together, Ollama, HuggingFace, and custom OpenAI-compatible APIs.
    """

    def __init__(
        self,
        provider: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        is_fallback: bool = False,
    ):
        self._provider = provider.lower() if provider else None
        self._api_key = api_key
        self._model = model
        self._base_url = base_url
        self._is_fallback = is_fallback

    def _effective_provider(self) -> str:
        if self._provider:
            return self._provider
        if self._is_fallback:
            return (settings.llm_fallback_provider or "huggingface").lower()
        return (settings.llm_provider or "groq").lower()

    def _effective_api_key(self) -> str:
        if self._api_key:
            return self._api_key
        if self._is_fallback:
            return settings.llm_fallback_api_key
        # If provider uses server default provider, inherit server API key
        if not self._provider or self._provider == (settings.llm_provider or "groq").lower():
            return settings.llm_api_key
        return ""

    def _effective_model(self) -> str:
        if self._model:
            return self._model
        if self._is_fallback:
            return settings.llm_fallback_model
        provider = self._effective_provider()
        if not self._provider or self._provider == (settings.llm_provider or "groq").lower():
            return settings.llm_model
        return PROVIDER_DEFAULT_MODELS.get(provider, settings.llm_model)

    def _effective_base_url(self) -> str:
        if self._base_url:
            return self._base_url
        if self._is_fallback:
            return settings.llm_fallback_base_url
        provider = self._effective_provider()
        if (not self._provider or self._provider == (settings.llm_provider or "groq").lower()) and settings.llm_base_url:
            return settings.llm_base_url
        return _resolve_endpoint(provider)

    def _build_headers(self, provider: str, api_key: str) -> dict:
        """Build auth headers appropriate for the provider."""
        headers = {
            "Content-Type": "application/json",
        }
        if provider == "anthropic":
            headers["x-api-key"] = api_key
            headers["anthropic-version"] = "2023-06-01"
        else:
            effective_key = api_key or ("ollama" if provider == "ollama" else "")
            if effective_key:
                headers["Authorization"] = f"Bearer {effective_key}"

        if provider == "openrouter":
            headers["HTTP-Referer"] = "https://thread-research.app"
            headers["X-Title"] = "THREAD Autonomous Research"

        return headers

    def _build_payload(self, provider: str, model: str, system_prompt: str, user_prompt: str) -> dict:
        """Build the request payload appropriate for the provider."""
        if provider == "anthropic":
            return {
                "model": model,
                "system": system_prompt,
                "messages": [
                    {"role": "user", "content": user_prompt}
                ],
                "max_tokens": 1500,
                "temperature": 0.2,
            }

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.2,
            "max_tokens": 1500,
        }

        if provider in ("groq", "openai", "gemini", "openrouter", "together", "ollama", "custom"):
            payload["response_format"] = {"type": "json_object"}

        return payload

    def _extract_content(self, provider: str, data: dict) -> str:
        """Extract generated text from the response based on provider format."""
        if provider == "anthropic":
            content_blocks = data.get("content", [])
            if content_blocks and isinstance(content_blocks, list):
                return "".join(
                    block.get("text", "") for block in content_blocks if block.get("type") == "text"
                ) or content_blocks[0].get("text", "")
            return ""

        if "choices" not in data or not data["choices"]:
            raise Exception(f"Malformed response from {provider} API (missing 'choices').")
        return data["choices"][0]["message"].get("content", "")

    def _extract_usage_tokens(self, provider: str, data: dict) -> int:
        """Extract total token count from response."""
        if provider == "anthropic":
            usage = data.get("usage", {})
            return usage.get("input_tokens", 0) + usage.get("output_tokens", 0)
        return data.get("usage", {}).get("total_tokens", 0)

    async def generate_structured(self, prompt: str, schema: Type[T]) -> T:
        provider = self._effective_provider()
        api_key = self._effective_api_key()
        model = self._effective_model()
        base_url = self._effective_base_url()

        # Validate key requirement (Ollama local doesn't require an API key)
        if provider not in ("ollama",) and (not api_key or api_key == "your_groq_api_key_here"):
            if self._is_fallback:
                raise ProviderQuotaExhausted(
                    f"{provider} fallback is not configured (no API key)."
                )
            raise ValueError(f"No API key provided for {provider}. Cannot generate structured output.")

        import httpx

        json_schema = schema.model_json_schema()

        system_prompt = (
            "You are a structured data extraction AI.\n"
            "You must generate a valid JSON object containing real data that conforms to the schema below.\n"
            "DO NOT output the JSON schema itself. Output only an instance of data that validates against the schema.\n"
            f"Schema: {json.dumps(json_schema)}\n"
            "IMPORTANT: All numeric values (floats like 0.9) MUST be JSON numbers, never spelled-out words.\n"
            "IMPORTANT: Output ONLY the JSON object, no markdown code fences, no explanations."
        )

        max_prompt_len = PROVIDER_PROMPT_LIMITS.get(provider, 3500)
        truncated_prompt = _smart_truncate(prompt, max_prompt_len)

        payload = self._build_payload(provider, model, system_prompt, truncated_prompt)
        headers = self._build_headers(provider, api_key)

        limiter = get_provider_limiter(provider)
        max_tpm_retries = 2
        tpm_retry_count = 0
        json_retry_count = 0

        estimated_tokens = int(len(truncated_prompt) / 4) + 1500

        while True:
            # Skip global_limiter only for fallback calls if already handled? No, per-provider limiter isolates them cleanly!
            await limiter.acquire(estimated_tokens)
            try:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    response = await client.post(
                        base_url,
                        headers=headers,
                        json=payload
                    )

                if response.status_code == 200:
                    data = response.json()
                    actual_tokens = self._extract_usage_tokens(provider, data) or estimated_tokens
                    await limiter.release(estimated_tokens, actual_tokens)
                else:
                    await limiter.release(estimated_tokens, estimated_tokens)

            except Exception:
                limiter.release_on_exception()
                raise

            if response.status_code == 400 and "json_validate_failed" in response.text:
                if json_retry_count < max_tpm_retries:
                    json_retry_count += 1
                    logger.warning(
                        f"[LLM] {provider} json_validate_failed for model '{model}'. "
                        f"Retry {json_retry_count}/{max_tpm_retries} after 1.0s. "
                        f"Details: {response.text[:200]}"
                    )
                    await asyncio.sleep(1.0)
                    continue
                else:
                    logger.error(
                        f"[LLM] {provider} json_validate_failed exceeded after {max_tpm_retries} retries."
                    )
                    raise Exception(
                        f"{provider} json_validate_failed after {max_tpm_retries} retries. "
                        f"Original error: {response.text}"
                    )

            if response.status_code == 429:
                rate_type = _classify_429(response.text)

                if rate_type == "tpd" or self._is_fallback:
                    logger.warning(
                        f"[LLM] {provider} quota/rate limit exhausted for model '{model}'. "
                        f"Raising ProviderQuotaExhausted."
                    )
                    raise ProviderQuotaExhausted(
                        f"{provider} quota (TPD) exhausted for model '{model}'. "
                        f"Original error: {response.text}"
                    )

                retry_after = _parse_retry_after_seconds(response.text) or 5.0
                await limiter.handle_429(retry_after)

                if tpm_retry_count < max_tpm_retries:
                    tpm_retry_count += 1
                    logger.warning(
                        f"[LLM] primary_rate_limited provider={provider} model='{model}'. "
                        f"Retry {tpm_retry_count}/{max_tpm_retries}."
                    )
                    continue
                else:
                    raise ProviderQuotaExhausted(
                        f"{provider} TPM rate limit exceeded for model '{model}'. "
                        f"Original error: {response.text}"
                    )

            if response.status_code != 200:
                raise Exception(f"{provider} API Error {response.status_code}: {response.text}")

            data = response.json()
            message_content = self._extract_content(provider, data)

            if not message_content:
                raise Exception(f"{provider} API returned empty content.")

            # Strip markdown code fences if present (common with Gemini/Claude)
            cleaned = message_content.strip()
            if cleaned.startswith("```json"):
                cleaned = cleaned[7:]
            elif cleaned.startswith("```"):
                cleaned = cleaned[3:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
            cleaned = cleaned.strip()

            try:
                parsed_json = json.loads(cleaned)
                logger.debug(
                    f"[LLM] provider_capability_normalized provider={provider} "
                    f"model={model} structured_output=ok"
                )
                return schema.model_validate(parsed_json)
            except Exception as e:
                raise Exception(
                    f"Failed to parse or validate JSON from {provider}: {e}\n"
                    f"Response: {message_content[:500]}"
                )


class DefaultLLMProvider(UnifiedLLMProvider):
    """Primary LLM provider — backward-compatible class reading active settings dynamically."""

    def __init__(self, model: str | None = None):
        super().__init__(
            provider=None,
            api_key=None,
            model=model,
            base_url=None,
            is_fallback=False,
        )


class HuggingFaceLLMProvider(UnifiedLLMProvider):
    """Fallback LLM provider using HuggingFace's Inference API."""

    def __init__(self, model: str | None = None):
        super().__init__(
            provider="huggingface",
            api_key=None,
            model=model,
            base_url=None,
            is_fallback=True,
        )


class WithFallbackLLMProvider:
    """
    Thin decorator that wraps a primary LLMProvider with a fallback.
    
    On ProviderQuotaExhausted from the primary, delegates to the fallback.
    On any other error from the primary, propagates immediately.
    """

    def __init__(self, primary: LLMProvider, fallback: LLMProvider):
        self._primary = primary
        self._fallback = fallback

    async def generate_structured(self, prompt: str, schema: Type[T]) -> T:
        try:
            return await self._primary.generate_structured(prompt, schema)
        except ProviderQuotaExhausted as e:
            logger.warning(
                f"[LLM] Primary provider quota exhausted. Activating fallback. Reason: {e}"
            )
            return await self._fallback.generate_structured(prompt, schema)


class FakeLLMProvider(LLMProvider):
    async def generate_structured(self, prompt: str, schema: Type[T]) -> T:
        if schema.__name__ == "GeneratedPersona":
            from app.schemas.persona import GeneratedPersona, GeneratedResearchThread, GeneratedResearchQuestion
            return GeneratedPersona(
                voice_style="Analytical and concise",
                technicality=0.8,
                skepticism=0.9,
                formality=0.7,
                preferred_content_types=["Research Papers", "Technical Docs"],
                avoided_content_types=["Hype pieces", "Marketing material"],
                editorial_principles=["Evidence over hype", "Distinguish fact from interpretation"],
                evidence_preferences=["Primary sources", "Reproducible studies"],
                research_threads=[
                    GeneratedResearchThread(
                        title="Thread 1",
                        description="Test description 1",
                        priority=0.8,
                        questions=[
                            GeneratedResearchQuestion(question="Q1", importance=0.9, confidence=0.4),
                            GeneratedResearchQuestion(question="Q2", importance=0.7, confidence=0.6)
                        ]
                    ),
                    GeneratedResearchThread(
                        title="Thread 2",
                        description="Test description 2",
                        priority=0.9,
                        questions=[
                            GeneratedResearchQuestion(question="Q3", importance=0.8, confidence=0.3),
                            GeneratedResearchQuestion(question="Q4", importance=0.9, confidence=0.2)
                        ]
                    ),
                    GeneratedResearchThread(
                        title="Thread 3",
                        description="Test description 3",
                        priority=0.7,
                        questions=[
                            GeneratedResearchQuestion(question="Q5", importance=0.6, confidence=0.5),
                            GeneratedResearchQuestion(question="Q6", importance=0.7, confidence=0.7)
                        ]
                    )
                ]
            )

        if schema.__name__ == "GeneratedResearchQueries":
            from app.schemas.research import GeneratedResearchQueries, GeneratedResearchQuery
            return GeneratedResearchQueries(
                queries=[
                    GeneratedResearchQuery(query="Test Query 1", angle="OVERVIEW", reason="Get broad context."),
                    GeneratedResearchQuery(query="Test Query 2", angle="EMPIRICAL", reason="Find hard data.")
                ]
            )

        if schema.__name__ == "GeneratedEvidenceExtraction":
            from app.schemas.research import GeneratedEvidenceExtraction, ExtractedEvidence

            if "Grounded Claim Test Content" in prompt:
                evidence_text = "Grounded Claim Test Content"
            else:
                evidence_text = "This text is magically in the source"

            return GeneratedEvidenceExtraction(
                evidence=[
                    ExtractedEvidence(
                        claim="Fake extracted claim",
                        evidence_text=evidence_text,
                        context="Test context",
                        relevance_score=0.9,
                        confidence=0.8,
                        polarity="SUPPORTS"
                    )
                ]
            )

        if schema.__name__ == "GeneratedBeliefSynthesis":
            from app.schemas.belief import GeneratedBeliefSynthesis, GeneratedBelief
            import re

            ids = re.findall(r"ID: ([-_a-zA-Z0-9]+)", prompt)
            supports = [ids[0]] if len(ids) > 0 else []
            contradicts = [ids[1]] if len(ids) > 1 else []

            return GeneratedBeliefSynthesis(
                beliefs=[
                    GeneratedBelief(
                        statement="Fake synthesized belief.",
                        scope="General testing",
                        importance=0.9,
                        initial_confidence=0.6,
                        supporting_evidence_ids=supports,
                        contradicting_evidence_ids=contradicts,
                        qualifying_evidence_ids=[]
                    )
                ]
            )

        if schema.__name__ == "BeliefRevisionAnalysis":
            from app.schemas.belief import BeliefRevisionAnalysis, EvidenceAnalysis
            import re

            ids = re.findall(r"ID: ([-_a-zA-Z0-9]+)", prompt)
            rel = "SUPPORTS"
            if "contradict" in prompt.lower():
                rel = "CONTRADICTS"

            analyses = []
            for ev_id in ids:
                analyses.append(
                    EvidenceAnalysis(
                        evidence_id=ev_id,
                        relationship=rel,
                        reason="Determined by fake LLM."
                    )
                )

            return BeliefRevisionAnalysis(belief_id="ignored", analyses=analyses)

        elif schema.__name__ == "GeneratedEditorialCandidate":
            from app.schemas.editorial import GeneratedEditorialCandidate

            sig = 0.5
            rel = 0.8
            if "contradict" in prompt.lower():
                sig = 0.9

            return GeneratedEditorialCandidate(
                headline="Fake Editorial Headline",
                summary="Fake editorial summary.",
                editorial_significance=sig,
                relevance_score=rel
            )

        elif schema.__name__ == "GeneratedPost":
            from app.schemas.editorial import GeneratedPost, GeneratedEditorialRationale
            import random
            import string

            unique_words_list = []
            for _ in range(25):
                word = "".join(random.choices(string.ascii_lowercase, k=8))
                unique_words_list.append(word)
            unique_words = " ".join(unique_words_list)

            return GeneratedPost(
                text=f"This is a fake generated post about artificial intelligence safety research. {unique_words}",
                editorial_angle="Fake Angle",
                fact_claims=["Fake fact 1"],
                interpretation="Fake interpretation",
                uncertainty_level="Low",
                rationale=GeneratedEditorialRationale(
                    why_selected="Fake why selected",
                    why_now="Fake why now",
                    why_not_alternatives="Fake alternatives",
                    memory_used="Fake memory used",
                    belief_change="Fake belief change",
                    evidence_basis="Fake evidence basis"
                ),
                source_ids=[],
                requires_image=False,
                image_prompt=None,
            )

        else:
            raise ValueError(f"Unknown schema type: {schema.__name__}")


# ---------------------------------------------------------------------------
# Provider factory functions
# ---------------------------------------------------------------------------

def _wrap_with_fallback(primary: LLMProvider, provider_name: str, model_name: str) -> LLMProvider:
    if settings.llm_fallback_provider and settings.llm_fallback_api_key:
        fallback = UnifiedLLMProvider(
            provider=settings.llm_fallback_provider,
            api_key=None,
            model=None,
            base_url=None,
            is_fallback=True,
        )
        logger.debug(
            f"[LLM] WithFallbackLLMProvider active: "
            f"primary={provider_name}/{model_name}, "
            f"fallback={settings.llm_fallback_provider}/{settings.llm_fallback_model}"
        )
        return WithFallbackLLMProvider(primary=primary, fallback=fallback)
    return primary


def get_llm_provider_for_config(
    provider: str | None = None,
    model: str | None = None,
    model_fast: str | None = None,
    api_key: str | None = None,
    base_url: str | None = None,
    fast: bool = False,
) -> LLMProvider:
    """
    Build an LLMProvider for an agent-specific config (falling back to global settings).
    Allows multiple agents in the same app to use different providers/models/keys.
    """
    eff_provider = (provider or settings.llm_provider or "groq").lower()
    if eff_provider == "fake":
        return FakeLLMProvider()

    if fast:
        eff_model = model_fast or model or (
            settings.effective_fast_model if eff_provider == (settings.llm_provider or "groq").lower()
            else PROVIDER_DEFAULT_MODELS.get(eff_provider, settings.llm_model)
        )
    else:
        eff_model = model or (
            settings.llm_model if eff_provider == (settings.llm_provider or "groq").lower()
            else PROVIDER_DEFAULT_MODELS.get(eff_provider, settings.llm_model)
        )

    primary = UnifiedLLMProvider(
        provider=eff_provider,
        api_key=api_key,
        model=eff_model,
        base_url=base_url,
        is_fallback=False,
    )
    return _wrap_with_fallback(primary, eff_provider, eff_model)


def get_llm_provider() -> LLMProvider:
    """Returns the global primary LLM provider."""
    return get_llm_provider_for_config(fast=False)


def get_fast_llm_provider() -> LLMProvider:
    """Returns the global fast LLM provider for high-volume operations."""
    return get_llm_provider_for_config(fast=True)
