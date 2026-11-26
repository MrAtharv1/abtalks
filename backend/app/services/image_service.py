"""
Image generation service for THREAD posts.

Generates contextual images for published posts ONLY when enabled/requested
using either:
  - Pollinations.ai (free, no API key required)
  - OpenAI DALL-E 3 (requires IMAGE_API_KEY or OpenAI key)
"""
import logging
import hashlib
import urllib.parse

from app.config import settings

logger = logging.getLogger("thread")


async def generate_post_image(
    post_text: str,
    belief_statement: str = "",
    style: str = "editorial",
    custom_prompt: str | None = None,
    force: bool = False,
) -> str | None:
    """
    Generate an image for a post and return the URL.

    Args:
        post_text: The post body text
        belief_statement: Optional belief context for better image prompts
        style: Image style hint ("editorial", "abstract", "infographic")
        custom_prompt: Optional LLM-authored visual prompt when requires_image=True
        force: Generate even if global image_generation_enabled is False (e.g. per-agent override)

    Returns:
        Image URL string, or None if generation is disabled or fails
    """
    if not force and not settings.image_generation_enabled:
        return None

    try:
        image_prompt = _build_image_prompt(post_text, belief_statement, style, custom_prompt)

        if settings.image_provider == "pollinations":
            return await _generate_pollinations(image_prompt)
        elif settings.image_provider == "openai":
            return await _generate_openai_dalle(image_prompt)
        else:
            logger.warning(f"[IMAGE] Unknown image provider: {settings.image_provider}")
            return None

    except Exception as e:
        logger.error(f"[IMAGE] Image generation failed: {e}")
        return None


def _build_image_prompt(
    post_text: str,
    belief_statement: str,
    style: str,
    custom_prompt: str | None = None,
) -> str:
    """Build a concise, clean visual illustration prompt (no embedded text)."""
    style_prefix = {
        "editorial": "Minimal modern editorial technical illustration, clean composition, no text:",
        "abstract": "Abstract geometric data visualization art, no text:",
        "infographic": "Clean schematic diagram illustration, minimalist, no text:",
    }.get(style, "Minimal editorial illustration, no text:")

    if custom_prompt and custom_prompt.strip():
        return f"{style_prefix} {custom_prompt.strip()}"[:280]

    sentences = post_text.replace("\n", " ").split(".")
    core = ". ".join(s.strip() for s in sentences[:2] if s.strip())[:120]
    prompt = f"{style_prefix} {core}"

    if belief_statement:
        prompt += f". Concept: {belief_statement[:60]}"

    return prompt[:280]


async def _generate_pollinations(prompt: str) -> str:
    """
    Generate image via Pollinations.ai (free, no API key required).
    Returns a deterministic URL that renders the image on demand.
    """
    encoded_prompt = urllib.parse.quote(prompt)
    seed = int(hashlib.md5(prompt.encode()).hexdigest()[:8], 16) % 100000
    url = f"https://image.pollinations.ai/prompt/{encoded_prompt}?width=800&height=420&seed={seed}&nologo=true"

    logger.info(f"[IMAGE] Pollinations image URL prepared: seed={seed}")
    return url


async def _generate_openai_dalle(prompt: str) -> str | None:
    """Generate image via OpenAI DALL-E 3 API."""
    api_key = settings.image_api_key or (
        settings.llm_api_key if settings.llm_provider == "openai" else ""
    )
    if not api_key:
        logger.warning("[IMAGE] OpenAI DALL-E requires IMAGE_API_KEY; falling back to Pollinations")
        return await _generate_pollinations(prompt)

    import httpx

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    payload = {
        "model": "dall-e-3",
        "prompt": prompt,
        "n": 1,
        "size": "1792x1024",
        "quality": "standard",
    }

    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/images/generations",
                headers=headers,
                json=payload,
            )

        if response.status_code != 200:
            logger.error(f"[IMAGE] DALL-E API error {response.status_code}: {response.text[:200]}")
            return None

        data = response.json()
        image_url = data["data"][0]["url"]
        logger.info("[IMAGE] DALL-E image generated successfully")
        return image_url

    except Exception as e:
        logger.error(f"[IMAGE] DALL-E generation failed: {e}")
        return None
