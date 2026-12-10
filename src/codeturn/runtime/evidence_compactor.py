from codeturn.domain.context import EvidenceFacts
from codeturn.domain.context_ledger import EvidenceLedger
from codeturn.domain.enums import TestStatus
from codeturn.domain.tooling import ToolEvidence


class TurnEvidenceCompactor:
    def compact(self, evidence: tuple[ToolEvidence, ...]) -> EvidenceFacts:
        modified_files: list[str] = []
        repository_facts: list[str] = []
        failed_attempts: list[str] = []
        tool_calls: list[str] = []
        last_test_status = TestStatus.UNKNOWN

        for item in evidence:
            tool_calls.append(item.tool_name)
            data = item.observation.structured_data
            if item.tool_name == "apply_patch":
                for path in data.get("changed_paths", []):
                    if isinstance(path, str) and path not in modified_files:
                        modified_files.append(path)
            if item.tool_name == "read_file" and isinstance(data.get("path"), str):
                fact = f"read file {data['path']}"
                if fact not in repository_facts:
                    repository_facts.append(fact)
            if item.tool_name == "list_files" and isinstance(data.get("entries"), list):
                repository_facts.append(f"listed {len(data['entries'])} repository entries")
            if item.tool_name == "run_tests" and isinstance(data.get("exit_code"), int):
                last_test_status = (
                    TestStatus.PASSED if data["exit_code"] == 0 else TestStatus.FAILED
                )
            if item.observation.status.value in {"FAILED", "DENIED"}:
                failed_attempts.append(f"{item.tool_name}: {item.observation.summary}")
            elif item.tool_name == "run_tests" and last_test_status is TestStatus.FAILED:
                failed_attempts.append(f"run_tests: {item.observation.summary}")

        return EvidenceFacts(
            tool_calls=tuple(tool_calls[-100:]),
            modified_files=tuple(modified_files),
            repository_facts=tuple(repository_facts[-50:]),
            last_test_status=last_test_status,
            failed_attempts=tuple(failed_attempts[-30:]),
        )

    def compact_ledger(self, ledger: EvidenceLedger) -> EvidenceFacts:
        repository_facts: list[str] = []
        for record in ledger.records:
            for fact in record.key_facts:
                if fact not in repository_facts:
                    repository_facts.append(fact)
        last_test_status = TestStatus.UNKNOWN
        if ledger.coverage.test_runs:
            last_test_status = (
                TestStatus.PASSED
                if ledger.coverage.test_runs[-1].exit_code == 0
                else TestStatus.FAILED
            )
        return EvidenceFacts(
            tool_calls=tuple(record.tool_name for record in ledger.records[-200:]),
            modified_files=ledger.coverage.modified_files,
            repository_facts=tuple(repository_facts[-200:]),
            last_test_status=last_test_status,
            failed_attempts=ledger.coverage.known_gaps[-100:],
        )
