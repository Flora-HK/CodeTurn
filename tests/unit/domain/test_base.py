from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from repairpilot.domain.base import BoundedJsonObject, DomainModel, UtcDateTime


class ExampleModel(DomainModel):
    created_at: UtcDateTime


class JsonExample(DomainModel):
    value: BoundedJsonObject


def test_domain_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ExampleModel.model_validate(
            {
                "created_at": datetime(2026, 11, 27, tzinfo=UTC),
                "extra": True,
            }
        )


def test_domain_model_is_frozen() -> None:
    model = ExampleModel(created_at=datetime(2026, 11, 27, tzinfo=UTC))
    with pytest.raises(ValidationError):
        model.created_at = datetime(2026, 11, 28, tzinfo=UTC)


def test_utc_datetime_is_normalized() -> None:
    source = datetime(2026, 11, 27, 20, tzinfo=timezone(timedelta(hours=8)))
    model = ExampleModel(created_at=source)
    assert model.created_at == datetime(2026, 11, 27, 12, tzinfo=UTC)


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValidationError):
        ExampleModel(created_at=datetime(2026, 11, 27, 12))


def test_json_object_larger_than_64_kib_is_rejected() -> None:
    with pytest.raises(ValidationError):
        JsonExample(value={"content": "x" * 65_536})
