import pytest

from repairpilot.adapters.sandbox.policy import TestCommandPolicy
from repairpilot.domain.errors import ToolDenied
from tests.support.factories import make_run


def test_command_must_match_run_spec_and_allowed_prefix() -> None:
    policy = TestCommandPolicy()

    assert policy.resolve(
        make_run(),
        ("tests/test_value.py::test_value",),
    ) == (
        "pytest",
        "-q",
        "tests/test_value.py::test_value",
    )
    python_run = make_run().model_copy(
        update={
            "spec": make_run().spec.model_copy(
                update={"test_command": ("python", "-m", "pytest", "-q")}
            )
        }
    )
    assert policy.resolve(python_run, ()) == (
        "python",
        "-m",
        "pytest",
        "-q",
    )


def test_command_rejects_unlisted_executable() -> None:
    run = make_run().model_copy(
        update={
            "spec": make_run().spec.model_copy(update={"test_command": ("bash", "-c", "pytest")})
        }
    )
    with pytest.raises(ToolDenied):
        TestCommandPolicy().resolve(run, ())


def test_full_configured_command_in_targets_is_treated_as_no_targets() -> None:
    run = make_run().model_copy(
        update={
            "spec": make_run().spec.model_copy(
                update={"test_command": ("python", "-m", "pytest", "-q")}
            )
        }
    )

    assert (
        TestCommandPolicy().resolve(
            run,
            ("python", "-m", "pytest", "-q"),
        )
        == run.spec.test_command
    )


@pytest.mark.parametrize(
    "target",
    [
        "-k",
        "--pdb",
        "/tmp/test_value.py",
        "C:\\tests\\test_value.py",
        "../tests/test_value.py",
        "tests\\test_value.py",
        "",
        "tests/test_value.py --maxfail=1",
        "tests/test_value.py::",
    ],
)
def test_targets_reject_flags_absolute_paths_and_unsafe_node_ids(
    target: str,
) -> None:
    with pytest.raises(ToolDenied):
        TestCommandPolicy().resolve(make_run(), (target,))
