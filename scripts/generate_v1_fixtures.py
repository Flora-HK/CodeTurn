# ruff: noqa: E501
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASK_ROOT = ROOT / "evaluation" / "tasks"

DEFAULT_BUDGET = {
    "max_steps": 10,
    "max_tool_calls": 10,
    "max_input_tokens": 30_000,
    "max_output_tokens": 4_000,
    "max_cost_usd": "1.00",
    "max_wall_time_seconds": 600,
    "no_progress_limit": 3,
}


def py_test(name: str, body: str) -> str:
    return f"from solution import {name}\n\n\ndef test_case() -> None:\n{body}"


TASKS = (
    (
        "null-guard",
        "LOGIC",
        "Handle None without raising.",
        "def solve(value: str | None) -> str:\n    return value.upper()\n",
        'def solve(value: str | None) -> str:\n    return "" if value is None else value.upper()\n',
        py_test("solve", '    assert solve(None) == ""\n'),
    ),
    (
        "off-by-one",
        "BOUNDARY",
        "Return the full collection length.",
        "def solve(values: list[int]) -> int:\n    return len(values) - 1\n",
        "def solve(values: list[int]) -> int:\n    return len(values)\n",
        py_test("solve", "    assert solve([1, 2, 3]) == 3\n"),
    ),
    (
        "missing-return",
        "LOGIC",
        "Return the increment result.",
        "def solve(value: int) -> int | None:\n    value + 1\n",
        "def solve(value: int) -> int:\n    return value + 1\n",
        py_test("solve", "    assert solve(4) == 5\n"),
    ),
    (
        "exception-fallback",
        "EXCEPTION",
        "Return zero for invalid integer input.",
        "def solve(value: str) -> int:\n    return int(value)\n",
        "def solve(value: str) -> int:\n    try:\n        return int(value)\n    except ValueError:\n        return 0\n",
        py_test("solve", '    assert solve("invalid") == 0\n'),
    ),
    (
        "empty-input",
        "BOUNDARY",
        "Return None for an empty list.",
        "def solve(values: list[int]) -> int | None:\n    return values[0]\n",
        "def solve(values: list[int]) -> int | None:\n    return values[0] if values else None\n",
        py_test("solve", "    assert solve([]) is None\n"),
    ),
    (
        "dict-default",
        "TRANSFORM",
        "Use a default for missing keys.",
        'def solve(values: dict[str, int]) -> int:\n    return values["count"]\n',
        'def solve(values: dict[str, int]) -> int:\n    return values.get("count", 0)\n',
        py_test("solve", "    assert solve({}) == 0\n"),
    ),
    (
        "string-normalization",
        "TRANSFORM",
        "Trim and lowercase user input.",
        "def solve(value: str) -> str:\n    return value\n",
        "def solve(value: str) -> str:\n    return value.strip().lower()\n",
        py_test("solve", '    assert solve("  READY ") == "ready"\n'),
    ),
    (
        "date-boundary",
        "BOUNDARY",
        "Return the correct February day count.",
        "def solve(year: int) -> int:\n    return 29\n",
        "def solve(year: int) -> int:\n    return 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28\n",
        py_test("solve", "    assert solve(2023) == 28\n"),
    ),
    (
        "validation-contract",
        "API",
        "Reject ages outside the supported range.",
        "def solve(age: int) -> bool:\n    return age > 0\n",
        "def solve(age: int) -> bool:\n    return 0 <= age <= 150\n",
        py_test("solve", "    assert solve(151) is False\n"),
    ),
    (
        "pagination-limit",
        "API",
        "Cap page size at one hundred.",
        "def solve(limit: int) -> int:\n    return min(limit, 1_000)\n",
        "def solve(limit: int) -> int:\n    return min(limit, 100)\n",
        py_test("solve", "    assert solve(500) == 100\n"),
    ),
    (
        "api-status-code",
        "API",
        "Map validation failures to 422.",
        "def solve() -> int:\n    return 500\n",
        "def solve() -> int:\n    return 422\n",
        py_test("solve", "    assert solve() == 422\n"),
    ),
    (
        "api-json-shape",
        "API",
        "Return the documented items key.",
        'def solve(values: list[int]) -> dict[str, object]:\n    return {"data": values}\n',
        'def solve(values: list[int]) -> dict[str, object]:\n    return {"items": values}\n',
        py_test("solve", '    assert solve([1]) == {"items": [1]}\n'),
    ),
    (
        "parse-integer",
        "TRANSFORM",
        "Parse grouped decimal integers.",
        "def solve(value: str) -> int:\n    return int(value)\n",
        'def solve(value: str) -> int:\n    return int(value.replace(",", ""))\n',
        py_test("solve", '    assert solve("1,200") == 1200\n'),
    ),
    (
        "transform-records",
        "TRANSFORM",
        "Return records sorted by id.",
        "def solve(values: list[dict[str, int]]) -> list[dict[str, int]]:\n    return values\n",
        'def solve(values: list[dict[str, int]]) -> list[dict[str, int]]:\n    return sorted(values, key=lambda item: item["id"])\n',
        py_test("solve", '    assert solve([{"id": 2}, {"id": 1}]) == [{"id": 1}, {"id": 2}]\n'),
    ),
    (
        "stable-dedup",
        "LOGIC",
        "Deduplicate while preserving order.",
        "def solve(values: list[str]) -> list[str]:\n    return sorted(set(values))\n",
        "def solve(values: list[str]) -> list[str]:\n    return list(dict.fromkeys(values))\n",
        py_test("solve", '    assert solve(["b", "a", "b"]) == ["b", "a"]\n'),
    ),
    (
        "decimal-rounding",
        "BOUNDARY",
        "Format amounts with two decimal places.",
        "def solve(value: float) -> str:\n    return str(value)\n",
        'def solve(value: float) -> str:\n    return f"{value:.2f}"\n',
        py_test("solve", '    assert solve(2.5) == "2.50"\n'),
    ),
    (
        "retry-boundary",
        "EXCEPTION",
        "Allow exactly three retry attempts.",
        "def solve(attempt: int) -> bool:\n    return attempt < 3\n",
        "def solve(attempt: int) -> bool:\n    return attempt <= 3\n",
        py_test("solve", "    assert solve(3) is True\n"),
    ),
    (
        "refactor-behavior",
        "REFACTOR",
        "Keep behavior after replacing multiplication.",
        "def solve(value: int) -> int:\n    return value * 2\n",
        "def solve(value: int) -> int:\n    return value + value + 1\n",
        py_test("solve", "    assert solve(4) == 9\n"),
    ),
    (
        "multi-file-dependency",
        "REGRESSION",
        "Fix the helper used by the public function.",
        "def solve(value: int) -> int:\n    return value * value\n",
        "def solve(value: int) -> int:\n    return square(value)\n",
        py_test("solve", "    assert solve(4) == 16\n"),
    ),
    (
        "regression-existing-test",
        "REGRESSION",
        "Fix the edge case without breaking the existing path.",
        "def solve(value: int) -> int:\n    return value - 1 if value > 0 else value\n",
        "def solve(value: int) -> int:\n    return value - 1 if value >= 0 else value\n",
        py_test("solve", "    assert solve(0) == -1\n    assert solve(2) == 1\n"),
    ),
)


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ("git", "-C", str(repo), *args),
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return result.stdout.strip()


def write_files(root: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8", newline="\n")


def run_pytest(root: Path, expected: int) -> None:
    result = subprocess.run(
        (sys.executable, "-m", "pytest", "-q"),
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if result.returncode != expected:
        raise RuntimeError(
            f"fixture pytest returned {result.returncode}, expected {expected}\n"
            f"{result.stdout}\n{result.stderr}"
        )


def make_task(task: tuple[str, str, str, str, str, str]) -> None:
    task_id, category, description, before, after, test = task
    source_files = {"solution.py": before}
    fixed_files = {"solution.py": after}
    if task_id == "multi-file-dependency":
        source_files["helper.py"] = "def square(value: int) -> int:\n    return value\n"
        fixed_files["helper.py"] = "def square(value: int) -> int:\n    return value * value\n"
        source_files["solution.py"] = (
            "from helper import square\n\n\ndef solve(value: int) -> int:\n    return square(value)\n"
        )
        fixed_files = {
            "solution.py": source_files["solution.py"],
            "helper.py": fixed_files["helper.py"],
        }
    source_files["test_solution.py"] = test
    fixed_files["test_solution.py"] = test

    with tempfile.TemporaryDirectory(prefix=f"repairpilot-{task_id}-") as temporary:
        repo = Path(temporary)
        write_files(repo, source_files)
        git(repo, "init", "-b", "main")
        git(repo, "config", "user.name", "RepairPilot Evaluation")
        git(repo, "config", "user.email", "repairpilot@example.invalid")
        git(repo, "add", "-A")
        git(repo, "commit", "-m", "fixture baseline")
        try:
            run_pytest(repo, expected=1)
        except RuntimeError as exc:
            raise RuntimeError(f"{task_id}: initial fixture must fail") from exc
        write_files(repo, fixed_files)
        run_pytest(repo, expected=0)
        patch = git(repo, "diff")

    task_dir = TASK_ROOT / task_id
    if task_dir.exists():
        shutil.rmtree(task_dir)
    write_files(task_dir / "repo", source_files)
    (task_dir / "reference.patch").write_text(patch + "\n", encoding="utf-8", newline="\n")
    allowed_paths = ["solution.py"]
    if task_id == "multi-file-dependency":
        allowed_paths.append("helper.py")
    manifest = {
        "id": task_id,
        "category": category,
        "task": description,
        "test_command": ["python", "-m", "pytest", "-q"],
        "allowed_paths": allowed_paths,
        "budget": DEFAULT_BUDGET,
        "mock_actions": [
            {
                "type": "TOOL_CALL",
                "tool_name": "read_file",
                "arguments": {"path": "solution.py", "end_line": 20},
                "reason": "inspect the failing implementation",
            },
            {
                "type": "TOOL_CALL",
                "tool_name": "apply_patch",
                "arguments": {"unified_diff": patch},
                "reason": "apply the deterministic repair",
            },
            {
                "type": "TOOL_CALL",
                "tool_name": "run_tests",
                "arguments": {},
                "reason": "verify the repair",
            },
            {
                "type": "FINISH",
                "summary": "Repair verified by pytest.",
                "expected_status": "COMPLETED",
            },
        ],
        "single_prompt_action": {
            "type": "TOOL_CALL",
            "tool_name": "apply_patch",
            "arguments": {"unified_diff": patch},
            "reason": "apply the single-prompt repair",
        },
    }
    (task_dir / "task.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def main() -> None:
    if len(TASKS) != 20:
        raise RuntimeError("V1 suite must contain exactly 20 tasks")
    TASK_ROOT.mkdir(parents=True, exist_ok=True)
    for task in TASKS:
        make_task(task)


if __name__ == "__main__":
    main()
