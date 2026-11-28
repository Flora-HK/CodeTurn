import asyncio
import json
from collections.abc import Coroutine
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any
from uuid import UUID, uuid4

import typer
from pydantic import BaseModel

from repairpilot import __version__
from repairpilot.api.projections import artifact_response, event_response, run_response
from repairpilot.application.errors import ApplicationError
from repairpilot.application.runs import (
    CreateRunCommand,
    RepositoryKind,
    RepositorySelection,
)
from repairpilot.composition import application_services
from repairpilot.config.settings import get_settings
from repairpilot.domain.budgets import RunBudget
from repairpilot.domain.errors import DomainError
from repairpilot.evaluation.cli import run_evaluation

app = typer.Typer(no_args_is_help=True)


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
        ),
    ] = False,
) -> None:
    """Run RepairPilot commands."""
    _ = version


@app.command()
def version() -> None:
    """Print the installed RepairPilot version."""
    typer.echo(__version__)


@app.command()
def doctor() -> None:
    """Print a non-sensitive configuration summary."""
    settings = get_settings()
    typer.echo(f"environment={settings.environment}")
    typer.echo(f"host={settings.host}")
    typer.echo(f"api_token={'configured' if settings.api_token else 'not-configured'}")


@app.command()
def run(
    task: Annotated[str, typer.Option("--task")],
    fixture_id: Annotated[str | None, typer.Option("--fixture-id")] = None,
    local_path: Annotated[str | None, typer.Option("--local-path")] = None,
    base_commit: Annotated[str | None, typer.Option("--base-commit")] = None,
    test_command: Annotated[
        list[str] | None,
        typer.Option("--test-command"),
    ] = None,
    provider_profile: Annotated[str, typer.Option("--provider-profile")] = "mock",
    max_steps: Annotated[int, typer.Option("--max-steps")] = 8,
    max_tool_calls: Annotated[int, typer.Option("--max-tool-calls")] = 12,
    max_input_tokens: Annotated[int, typer.Option("--max-input-tokens")] = 40_000,
    max_output_tokens: Annotated[int, typer.Option("--max-output-tokens")] = 8_000,
    max_cost_usd: Annotated[str, typer.Option("--max-cost-usd")] = "0.25",
    max_wall_time_seconds: Annotated[int, typer.Option("--max-wall-time-seconds")] = 900,
    no_progress_limit: Annotated[int, typer.Option("--no-progress-limit")] = 3,
    idempotency_key: Annotated[str | None, typer.Option("--idempotency-key")] = None,
) -> None:
    """Create and synchronously execute a Run."""
    key = _idempotency_key(idempotency_key)
    repository = _repository(fixture_id, local_path)
    command = CreateRunCommand(
        repository=repository,
        task=task,
        base_commit=base_commit,
        test_command=tuple(test_command or ("pytest", "-q")),
        allowed_paths=(),
        budget=RunBudget(
            max_steps=max_steps,
            max_tool_calls=max_tool_calls,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            max_cost_usd=Decimal(max_cost_usd),
            max_wall_time_seconds=max_wall_time_seconds,
            no_progress_limit=no_progress_limit,
        ),
        provider_profile=provider_profile,
    )

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            result = await services.run_service.create(command, idempotency_key=key)
            _echo_model(run_response(result.run))

    _invoke(execute())


@app.command()
def status(run_id: UUID) -> None:
    """Show a Run."""

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            _echo_model(run_response(await services.run_service.get(run_id)))

    _invoke(execute())


@app.command()
def events(
    run_id: UUID,
    after_sequence: Annotated[int, typer.Option("--after-sequence")] = 0,
) -> None:
    """Print Event projections."""

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            result = await services.run_service.list_events(
                run_id,
                after_sequence=after_sequence,
                limit=500,
            )
            typer.echo(
                json.dumps(
                    [event_response(event).model_dump(mode="json") for event in result],
                    ensure_ascii=False,
                )
            )

    _invoke(execute())


@app.command()
def artifacts(run_id: UUID) -> None:
    """Print Artifact metadata."""

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            result = await services.run_service.list_artifacts(run_id)
            typer.echo(
                json.dumps(
                    [artifact_response(item).model_dump(mode="json") for item in result],
                    ensure_ascii=False,
                )
            )

    _invoke(execute())


@app.command()
def artifact(
    run_id: UUID,
    artifact_id: UUID,
    output: Annotated[Path, typer.Option("--output")],
) -> None:
    """Write Artifact content to a file."""

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            _, content = await services.run_service.read_artifact(run_id, artifact_id)
            output.write_bytes(content)
            typer.echo(str(output))

    _invoke(execute())


@app.command()
def cancel(
    run_id: UUID,
    expected_version: Annotated[int, typer.Option("--expected-version")],
    reason: Annotated[str, typer.Option("--reason")] = "user_requested",
    idempotency_key: Annotated[str | None, typer.Option("--idempotency-key")] = None,
) -> None:
    """Cancel a Run."""
    key = _idempotency_key(idempotency_key)

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            result = await services.run_service.cancel(
                run_id,
                expected_version=expected_version,
                reason=reason,
                idempotency_key=key,
            )
            _echo_model(run_response(result.run))

    _invoke(execute())


@app.command()
def resume(
    run_id: UUID,
    expected_version: Annotated[int, typer.Option("--expected-version")],
    idempotency_key: Annotated[str | None, typer.Option("--idempotency-key")] = None,
) -> None:
    """Resume a Run."""
    key = _idempotency_key(idempotency_key)

    async def execute() -> None:
        async with application_services(get_settings()) as services:
            result = await services.run_service.resume(
                run_id,
                expected_version=expected_version,
                idempotency_key=key,
            )
            _echo_model(run_response(result.run))

    _invoke(execute())


@app.command("eval")
def evaluate(
    suite: Annotated[str, typer.Option("--suite")] = "v1",
    baseline: Annotated[list[str] | None, typer.Option("--baseline")] = None,
    provider_profile: Annotated[str, typer.Option("--provider-profile")] = "mock",
    task: Annotated[list[str] | None, typer.Option("--task")] = None,
    output_dir: Annotated[Path | None, typer.Option("--output-dir")] = None,
) -> None:
    """Run deterministic or real-model repair evaluation."""

    async def execute() -> None:
        _, json_path, markdown_path = await run_evaluation(
            get_settings(),
            suite=suite,
            baselines=tuple(baseline or ("b0", "b1", "b2")),
            provider_profile=provider_profile,
            task_ids=tuple(task or ()),
            output_dir=output_dir,
        )
        typer.echo(str(json_path))
        typer.echo(str(markdown_path))

    _invoke(execute())


def _repository(fixture_id: str | None, local_path: str | None) -> RepositorySelection:
    if bool(fixture_id) == bool(local_path):
        raise typer.BadParameter("provide exactly one of --fixture-id or --local-path")
    if fixture_id is not None:
        return RepositorySelection(
            kind=RepositoryKind.FIXTURE,
            fixture_id=fixture_id,
        )
    return RepositorySelection(
        kind=RepositoryKind.LOCAL_PATH,
        path=local_path,
    )


def _idempotency_key(value: str | None) -> str:
    if value is not None:
        return value
    generated = str(uuid4())
    typer.echo(f"idempotency_key={generated}", err=True)
    return generated


def _echo_model(model: BaseModel) -> None:
    dumped = model.model_dump(mode="json")
    typer.echo(json.dumps(dumped, ensure_ascii=False))


def _invoke(awaitable: Coroutine[Any, Any, None]) -> None:
    try:
        asyncio.run(awaitable)
    except (ApplicationError, DomainError) as exc:
        code = getattr(exc, "code", "INTERNAL_ERROR")
        typer.echo(f"error={getattr(code, 'value', code)}", err=True)
        raise typer.Exit(1) from None
    except Exception:
        typer.echo("error=INTERNAL_ERROR", err=True)
        raise typer.Exit(1) from None
