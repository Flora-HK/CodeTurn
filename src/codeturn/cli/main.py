import asyncio
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal

import typer

from codeturn import __version__
from codeturn.config.settings import get_settings
from codeturn.evaluation.cli import run_evaluation
from codeturn.evaluation.harness import run_evaluation_suite
from codeturn.evaluation.retrieval import run_retrieval_evaluation
from codeturn.evaluation.security_gate import run_security_gate

app = typer.Typer(no_args_is_help=True)
ROOT = Path(__file__).resolve().parents[3]


@app.command()
def version() -> None:
    """Print the installed CodeTurn version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Print a non-sensitive configuration summary."""
    settings = get_settings()
    typer.echo(f"environment={settings.environment}")
    typer.echo(f"host={settings.host}")
    typer.echo(f"database={'configured' if settings.database_url else 'not-configured'}")
    typer.echo(f"model={'configured' if settings.model_name else 'mock-demo'}")
    typer.echo(f"api_token={'configured' if settings.api_token else 'not-configured'}")


@app.command("eval")
def evaluate(
    suite: Annotated[str, typer.Option("--suite")] = "v1",
    baseline: Annotated[list[str] | None, typer.Option("--baseline")] = None,
    output_dir: Annotated[Path | None, typer.Option("--output-dir")] = None,
) -> None:
    """Run deterministic coding-agent evaluation."""
    path = asyncio.run(
        run_evaluation(
            suite=suite,
            baselines=tuple(baseline or ("b0", "b1", "b2")),
            output_dir=output_dir,
        )
    )
    typer.echo(str(path))


@app.command("eval-retrieval")
def evaluate_retrieval(
    suite: Annotated[Path, typer.Option("--suite")] = (
        ROOT / "evaluation" / "retrieval" / "suite.json"
    ),
    baseline: Annotated[list[str] | None, typer.Option("--baseline")] = None,
    model_cache_root: Annotated[Path, typer.Option("--model-cache-root")] = (
        ROOT / "artifacts" / "model-cache" / "fastembed"
    ),
    index_root: Annotated[Path, typer.Option("--index-root")] = (
        ROOT / "artifacts" / "repository-index"
    ),
    output: Annotated[Path, typer.Option("--output")] = (
        ROOT / "evaluation" / "reports" / "t05-retrieval.json"
    ),
) -> None:
    """Run fixed B0-B3 repository retrieval evaluation with real local ONNX models."""
    report = asyncio.run(
        run_retrieval_evaluation(
            root=ROOT,
            suite_path=suite,
            model_cache_root=model_cache_root,
            index_root=index_root,
            output=output,
            baselines=tuple(baseline or ("b0", "b1", "b2", "b3")),
        )
    )
    typer.echo(str(report.path))
    if not report.passed:
        raise typer.Exit(code=1)


@app.command("eval-harness")
def evaluate_harness(
    suite_dir: Annotated[Path, typer.Option("--suite-dir")] = (
        ROOT / "evaluation" / "suites" / "mechanics"
    ),
    output_root: Annotated[Path, typer.Option("--output-root")] = (
        ROOT / "evaluation" / "reports"
    ),
    run_id: Annotated[str, typer.Option("--run-id")] = "",
    agent_git_sha: Annotated[str, typer.Option("--agent-git-sha")] = "",
    case: Annotated[list[str] | None, typer.Option("--case")] = None,
    baseline: Annotated[list[str] | None, typer.Option("--baseline")] = None,
) -> None:
    """Run the manifest-backed evaluation harness."""
    selected_run_id = run_id or datetime.now(UTC).strftime("eval-%Y%m%dT%H%M%SZ")
    selected_sha = agent_git_sha or _current_git_sha()
    path = asyncio.run(
        run_evaluation_suite(
            suite_dir=suite_dir,
            output_root=output_root,
            run_id=selected_run_id,
            agent_git_sha=selected_sha,
            case_ids=tuple(case) if case else None,
            baselines=tuple(baseline or ("b2",)),
        )
    )
    typer.echo(str(path))


def _current_git_sha() -> str:
    completed = subprocess.run(
        ("git", "rev-parse", "HEAD"),
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return completed.stdout.strip()


@app.command("security-gate")
def security_gate_command(
    suite_dir: Annotated[Path, typer.Option("--suite-dir")] = (
        ROOT / "evaluation" / "suites" / "security"
    ),
    output_root: Annotated[Path, typer.Option("--output-root")] = (
        ROOT / "evaluation" / "reports" / "security"
    ),
    agent_git_sha: Annotated[str, typer.Option("--agent-git-sha")] = "",
    worker_report_contract: Annotated[
        Literal["PASS", "FAIL", "NOT_RUN"],
        typer.Option("--worker-report-contract"),
    ] = "NOT_RUN",
) -> None:
    """Run the deterministic B03-R1 security gate."""
    path = asyncio.run(
        run_security_gate(
            suite_dir=suite_dir,
            output_root=output_root,
            agent_git_sha=agent_git_sha or _current_git_sha(),
            worker_report_contract=worker_report_contract,
        )
    )
    typer.echo(str(path))
    if '"status": "PASS"' not in path.read_text(encoding="utf-8"):
        raise typer.Exit(code=1)
