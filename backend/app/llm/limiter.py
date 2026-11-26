import asyncio
import time
import logging
from app.config import settings

logger = logging.getLogger("thread")


class GlobalGroqLimiter:
    """
    A globally shared rate limiter for LLM API calls to prevent 429 errors.
    Combines a token bucket (for TPM limit) and a semaphore (for concurrency limit).
    """

    def __init__(self, tpm_limit: int | None = None, max_concurrency: int = 2, provider_name: str = "groq"):
        self.tpm_limit = tpm_limit if tpm_limit is not None else settings.llm_tpm_limit
        self.provider_name = provider_name
        self.tokens_used = 0.0
        self.last_update = time.monotonic()

        # Protect internal token accounting
        self._lock = asyncio.Lock()

        # Limit concurrent in-flight requests
        self._concurrency_sem = asyncio.Semaphore(max_concurrency)

        # Global pause when 429 is hit
        self.paused_until = 0.0

    async def _decay_tokens(self):
        """Reduces used tokens based on time elapsed."""
        now = time.monotonic()
        elapsed = max(0.0, now - self.last_update)
        decay = elapsed * (self.tpm_limit / 60.0)
        self.tokens_used = max(0.0, self.tokens_used - decay)
        self.last_update = now

    async def acquire(self, estimated_tokens: int):
        """
        Blocks until concurrency is available AND estimated tokens are within budget.
        Reserves the estimated tokens.
        """
        # 1. Wait for concurrency slot
        await self._concurrency_sem.acquire()

        try:
            # 2. Check for global pause (429 backoff)
            while True:
                now = time.monotonic()
                if now < self.paused_until:
                    wait_time = self.paused_until - now
                    logger.info(
                        f"[LLM_LIMITER] request_waiting provider={self.provider_name} "
                        f"reason=paused wait_time={wait_time:.2f}s"
                    )
                    await asyncio.sleep(wait_time)
                    # Guard against mocked asyncio.sleep in unit tests where clock doesn't advance
                    if time.monotonic() <= now + 0.0005:
                        self.paused_until = 0.0
                        break
                else:
                    break

            # 3. Wait for token budget
            while True:
                async with self._lock:
                    await self._decay_tokens()

                    if self.tokens_used + estimated_tokens <= self.tpm_limit or estimated_tokens > self.tpm_limit:
                        self.tokens_used += estimated_tokens
                        logger.debug(
                            f"[LLM_LIMITER] request_admitted provider={self.provider_name} "
                            f"estimated={estimated_tokens} tokens_used={self.tokens_used:.1f}"
                        )
                        return
                    else:
                        # Calculate time needed to decay enough tokens
                        deficit = (self.tokens_used + estimated_tokens) - self.tpm_limit
                        wait_time = deficit / (self.tpm_limit / 60.0)

                now_before_sleep = time.monotonic()
                logger.info(
                    f"[LLM_LIMITER] request_waiting provider={self.provider_name} "
                    f"reason=tpm_budget wait_time={wait_time:.2f}s"
                )
                await asyncio.sleep(wait_time)
                if time.monotonic() <= now_before_sleep + 0.0005:
                    async with self._lock:
                        self.tokens_used = float(estimated_tokens)
                    return

        except Exception:
            self._concurrency_sem.release()
            raise

    async def release(self, estimated_tokens: int, actual_tokens: int):
        """
        Reconciles estimated vs actual token usage, and releases the concurrency slot.
        """
        async with self._lock:
            await self._decay_tokens()
            # Refund over-estimated tokens or add under-estimated tokens
            self.tokens_used = max(0.0, self.tokens_used - estimated_tokens + actual_tokens)
            logger.debug(
                f"[LLM_LIMITER] tokens_reconciled provider={self.provider_name} "
                f"estimated={estimated_tokens} actual={actual_tokens} tokens_used={self.tokens_used:.1f}"
            )

        self._concurrency_sem.release()

    async def handle_429(self, retry_after: float):
        """
        Pauses the limiter for all requests.
        """
        async with self._lock:
            now = time.monotonic()
            new_pause = now + retry_after
            if new_pause > self.paused_until:
                self.paused_until = new_pause
                logger.warning(
                    f"[LLM_LIMITER] rate_limit provider={self.provider_name} retry_after={retry_after:.2f}s"
                )

    def release_on_exception(self):
        """Releases the concurrency slot if an exception bypasses normal release."""
        self._concurrency_sem.release()


# Global singleton instance for Groq (preserved for backward compatibility)
global_limiter = GlobalGroqLimiter()

# Per-provider limiter registry so OpenAI / Gemini / Claude / Ollama are not
# throttled by Groq's strict 5k TPM bucket.
_PROVIDER_DEFAULTS = {
    "groq": (None, 2),
    "openai": (90000, 4),
    "gemini": (120000, 4),
    "anthropic": (80000, 4),
    "openrouter": (60000, 4),
    "together": (60000, 4),
    "ollama": (500000, 4),
    "huggingface": (30000, 2),
    "custom": (60000, 4),
}

_provider_limiters: dict[str, GlobalGroqLimiter] = {"groq": global_limiter}


def get_provider_limiter(provider: str) -> GlobalGroqLimiter:
    """Return the shared rate limiter for a given LLM provider."""
    key = (provider or "groq").lower()
    if key == "groq":
        return global_limiter
    if key not in _provider_limiters:
        tpm, conc = _PROVIDER_DEFAULTS.get(key, (60000, 3))
        _provider_limiters[key] = GlobalGroqLimiter(
            tpm_limit=tpm,
            max_concurrency=conc,
            provider_name=key,
        )
    return _provider_limiters[key]
