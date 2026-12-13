from pathlib import Path

from codeturn.evaluation.loader import load_evaluation_case
from codeturn.evaluation.models import CaseValidationReport


def validate_case_inputs(case_dir: Path) -> CaseValidationReport:
    root = case_dir.resolve()
    case = load_evaluation_case(root)
    errors: list[str] = []
    fixture = (root / case.repository.fixture).resolve()
    if not fixture.is_relative_to(root) or not fixture.is_dir():
        errors.append("fixture repository is missing")
    if not (root / "reference.patch").is_file():
        errors.append("reference patch is missing")
    return CaseValidationReport(
        status="FAIL" if errors else "PASS",
        errors=tuple(errors),
    )
