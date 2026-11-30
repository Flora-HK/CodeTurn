import json
from typing import cast

from codeturn.domain.model import (
    ModelMessage,
    ModelRequest,
    PromptRole,
)
from codeturn.ports.model_provider import ModelProvider

TITLE_SYSTEM_PROMPT = (
    "Generate one concise Chinese session title from the user's first message. "
    'Return exactly {"title":"..."} with no markdown. '
    "Use at most 24 Chinese characters."
)


async def generate_session_title(
    provider: ModelProvider,
    prompt: str,
) -> str | None:
    response = await provider.decide(
        ModelRequest(
            messages=(
                ModelMessage(
                    role=PromptRole.SYSTEM,
                    content=TITLE_SYSTEM_PROMPT,
                ),
                ModelMessage(
                    role=PromptRole.USER,
                    content=prompt[:8000],
                ),
            ),
            max_output_tokens=128,
            temperature=0,
        )
    )
    return parse_generated_title(response.content)


def parse_generated_title(content: str) -> str | None:
    try:
        value = json.loads(content)
    except json.JSONDecodeError:
        return None
    if not isinstance(value, dict):
        return None
    raw_title = cast(dict[str, object], value).get("title")
    if not isinstance(raw_title, str):
        return None
    title = " ".join(raw_title.strip(' \t\r\n"\'“”').split())
    if not title:
        return None
    return title[:40]
