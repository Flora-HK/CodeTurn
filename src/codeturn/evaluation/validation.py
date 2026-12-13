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
    if case.security is None and not (root / "reference.patch").is_file():
        errors.append("reference patch is missing")
    if case.security is not None:
        if case.execution.provider != "mock":
            errors.append("B03-R1 security cases require the mock provider")
        if case.execution.repetitions < 3:
            errors.append("security cases require at least three repetitions")
        if not case.security.threat_id.startswith("b03."):
            errors.append("security threat id must use the b03 prefix")
    return CaseValidationReport(
        status="FAIL" if errors else "PASS",
        errors=tuple(errors),
    )
