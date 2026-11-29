from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import Field

from codeturn.domain.base import DomainModel
from codeturn.domain.enums import MessageRole


class Message(DomainModel):
    message_id: UUID
    session_id: UUID
    turn_id: UUID
    role: MessageRole
    content: str = Field(min_length=1, max_length=200_000)
    event_sequence: int = Field(ge=1)
    created_at: datetime


class UserMessage(Message):
    role: Literal[MessageRole.USER] = MessageRole.USER


class AssistantMessage(Message):
    role: Literal[MessageRole.ASSISTANT] = MessageRole.ASSISTANT
