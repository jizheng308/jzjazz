from __future__ import annotations

from collections import defaultdict
from typing import Callable

from .contracts import Event


Listener = Callable[[Event], None]


class EventBus:
    """Simple in-process pub/sub for stage collaboration."""

    def __init__(self) -> None:
        self._listeners: dict[str, list[Listener]] = defaultdict(list)
        self.history: list[Event] = []

    def on(self, event_name: str, listener: Listener) -> None:
        self._listeners[event_name].append(listener)

    def emit(self, event: Event) -> None:
        self.history.append(event)
        for listener in list(self._listeners.get(event.name, [])):
            listener(event)
        for listener in list(self._listeners.get("*", [])):
            listener(event)
