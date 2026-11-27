from pydantic import ValidationError

from repairpilot.domain.actions import ActionAdapter, AgentAction
from repairpilot.domain.errors import ErrorCode
from repairpilot.domain.model import ModelResponse


class ActionParseError(Exception):
    code = ErrorCode.ACTION_INVALID

    def __init__(self, message: str = "invalid action output") -> None:
        super().__init__(message)


class ActionParser:
    def parse(self, response: ModelResponse) -> AgentAction:
        try:
            return ActionAdapter.validate_json(response.content)
        except (ValidationError, ValueError) as exc:
            raise ActionParseError() from exc
