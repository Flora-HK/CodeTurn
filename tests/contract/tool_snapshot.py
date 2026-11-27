from typing import Any

from pydantic import TypeAdapter

from repairpilot.runtime.tools.catalog import DEFAULT_TOOL_DEFINITIONS


def build_tool_schema_snapshot() -> dict[str, Any]:
    return {
        item.name: {
            "arguments": TypeAdapter(item.arguments_model).json_schema(),
            "result": TypeAdapter(item.result_model).json_schema(),
        }
        for item in DEFAULT_TOOL_DEFINITIONS
    }


def build_tool_catalog_snapshot() -> list[dict[str, Any]]:
    return [
        {
            "name": item.name,
            "permission_mode": item.permission_mode.value,
            "risk_level": item.risk_level.value,
            "timeout_seconds": item.timeout_seconds,
            "max_output_bytes": item.max_output_bytes,
            "requires_artifact": item.requires_artifact,
            "has_side_effects": item.has_side_effects,
        }
        for item in DEFAULT_TOOL_DEFINITIONS
    ]
