import asyncio
import json

from codeturn.adapters.model.mock import DemoModelProvider
from codeturn.domain.model import ModelMessage, ModelRequest, PromptRole, TextBlock


def _request(tool_content: str) -> ModelRequest:
    return ModelRequest(
        messages=(
            ModelMessage(
                role=PromptRole.SYSTEM,
                content="Bound repository: README.md and src",
            ),
            ModelMessage(
                role=PromptRole.USER,
                content="请分析这个仓库的目录结构。",
            ),
            ModelMessage(
                role=PromptRole.TOOL,
                content=tool_content,
                tool_call_id="call-overview",
            ),
        ),
        max_output_tokens=1_000,
    )


def test_demo_provider_reads_repository_overview_from_model_view() -> None:
    request = _request(
        json.dumps(
            {
                "tool_name": "repository_overview",
                "status": "SUCCEEDED",
                "model_view_schema": "tool-view-v1",
                "model_view": {
                    "top_level": ["README.md", "src"],
                    "entry_files": ["README.md"],
                },
            }
        )
    )

    response = asyncio.run(DemoModelProvider().decide(request))
    text = next(block.text for block in response.blocks if isinstance(block, TextBlock))

    assert "隔离仓库中的可见文件" in text
    assert "- `README.md`" in text
    assert "- `src`" in text


def test_demo_provider_keeps_legacy_observation_compatibility() -> None:
    request = _request(
        json.dumps(
            {
                "observation": {
                    "structured_data": {
                        "top_level": ["README.md", "src"],
                    }
                }
            }
        )
    )

    response = asyncio.run(DemoModelProvider().decide(request))
    text = next(block.text for block in response.blocks if isinstance(block, TextBlock))

    assert "隔离仓库中的可见文件" in text
    assert "- `README.md`" in text
    assert "- `src`" in text
