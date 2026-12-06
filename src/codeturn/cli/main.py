import asyncio
from pathlib import Path
from typing import Annotated

import typer

from codeturn import __version__
from codeturn.config.settings import get_settings
from codeturn.evaluation.cli import run_evaluation
from codeturn.evaluation.retrieval import run_retrieval_evaluation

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
