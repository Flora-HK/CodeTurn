import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from repairpilot.evaluation.loader import load_task
from repairpilot.evaluation.models import EvaluationCategory


def task_payload(task_id: str = "null-guard") -> dict[str, Any]:
    return {
        "id": task_id,
        "category": "LOGIC",
        "task": "fix the null guard",
        "test_command": ["pytest", "-q"],
        "allowed_paths": ["src/"],
        "budget": {
            "max_steps": 4,
            "max_tool_calls": 4,
            "max_input_tokens": 10000,
            "max_output_tokens": 2000,
            "max_cost_usd": "1.00",
            "max_wall_time_seconds": 600,
            "no_progress_limit": 2,
        },
        "mock_actions": [
            {
                "type": "TOOL_CALL",
                "tool_name": "apply_patch",
                "arguments": {"unified_diff": "diff --git a/a.py b/a.py"},
                "reason": "fix",
            },
            {
                "type": "FINISH",
                "summary": "fixed",
                "expected_status": "COMPLETED",
            },
        ],
        "single_prompt_action": {
            "type": "TOOL_CALL",
            "tool_name": "apply_patch",
            "arguments": {"unified_diff": "diff --git a/a.py b/a.py"},
            "reason": "fix once",
        },
    }


def write_task(root: Path, task_id: str = "null-guard") -> Path:
    task_dir = root / task_id
    (task_dir / "repo").mkdir(parents=True)
    (task_dir / "reference.patch").write_text("diff --git a/a.py b/a.py\n", encoding="utf-8")
    (task_dir / "task.json").write_text(
        json.dumps(task_payload(task_id)),
        encoding="utf-8",
    )
    return task_dir


def test_loader_reads_strict_task_manifest(tmp_path: Path) -> None:
    task_dir = write_task(tmp_path)

    task = load_task(task_dir)

    assert task.id == "null-guard"
    assert task.category is EvaluationCategory.LOGIC
    assert task.single_prompt_action.tool_name == "apply_patch"


def test_loader_rejects_invalid_single_prompt_action(tmp_path: Path) -> None:
    payload = task_payload("bad-single")
    payload["single_prompt_action"]["tool_name"] = "read_file"
    bad_dir = tmp_path / "bad-single"
    (bad_dir / "repo").mkdir(parents=True)
    (bad_dir / "reference.patch").write_text("x", encoding="utf-8")
    (bad_dir / "task.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValidationError, match="apply_patch"):
        load_task(bad_dir)


def test_loader_rejects_id_directory_mismatch(tmp_path: Path) -> None:
    task_dir = write_task(tmp_path, "real-id")
    payload = task_payload("different-id")
    (task_dir / "task.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(ValueError, match="directory"):
        load_task(task_dir)
