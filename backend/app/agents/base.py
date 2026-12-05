"""Base abstractions for VeriDesk AI specialist subagents."""

from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

T = TypeVar("T")


@dataclass
class AgentResult(Generic[T]):
    """Standardized output envelope returned by every specialist subagent."""

    agent_name: str
    stage: str
    duration_ms: int
    output: T
    input_tokens: int = 0
    output_tokens: int = 0
    details: dict[str, Any] = field(default_factory=dict)

    def to_stage_log(self) -> dict[str, Any]:
        return {
            "agent": self.agent_name,
            "stage": self.stage,
            "status": "completed",
            "duration_ms": self.duration_ms,
            "details": self.details,
        }
