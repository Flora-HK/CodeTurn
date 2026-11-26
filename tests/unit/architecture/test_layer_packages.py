from pathlib import Path


def test_domain_does_not_import_infrastructure() -> None:
    root = Path(__file__).parents[3] / "src" / "repairpilot" / "domain"
    text = "\n".join(path.read_text(encoding="utf-8") for path in root.glob("*.py"))
    forbidden = ("fastapi", "sqlalchemy", "sqlmodel", "httpx", "docker")

    assert not any(f"import {name}" in text for name in forbidden)
