import typer

from codeturn import __version__
from codeturn.config.settings import get_settings

app = typer.Typer(no_args_is_help=True)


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
