import repairpilot


def test_package_exposes_version() -> None:
    assert repairpilot.__version__ == "0.1.0"
