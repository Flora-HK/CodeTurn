from typing import Annotated

import typer

from repairpilot import __version__
from repairpilot.config.settings import get_settings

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
