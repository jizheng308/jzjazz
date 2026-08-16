from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..bus import EventBus
from ..contracts import Event, PipelineConfig
from ..state import RunState


class BaseAgent(ABC):
    name: str = "base"

    def __init__(
        self,
        config: PipelineConfig,
        state: RunState,
        bus: EventBus,
    ) -> None:
        self.config = config
        self.state = state
        self.bus = bus

    def emit(self, name: str, payload: dict[str, Any] | None = None, job_id: str | None = None) -> None:
        self.bus.emit(
            Event(
                name=name,
                run_id=self.state.run_id,
                job_id=job_id,
                payload=payload or {},
            )
        )

    @abstractmethod
    def run(self, context: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
