from pydantic import TypeAdapter

from repairpilot.domain.actions import AgentAction
from repairpilot.domain.checkpoint import Checkpoint
from repairpilot.domain.events import AgentEvent

SNAPSHOT_ADAPTERS = {
    "action.schema.json": TypeAdapter(AgentAction),
    "event.schema.json": TypeAdapter(AgentEvent),
    "checkpoint.schema.json": TypeAdapter(Checkpoint),
}
