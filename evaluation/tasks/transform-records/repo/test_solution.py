from solution import solve


def test_case() -> None:
    assert solve([{"id": 2}, {"id": 1}]) == [{"id": 1}, {"id": 2}]
