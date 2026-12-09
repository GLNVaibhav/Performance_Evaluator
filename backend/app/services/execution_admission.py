"""Shared single-process execution admission and campaign deadline controls."""
from contextvars import ContextVar
from dataclasses import dataclass
from threading import RLock
from time import monotonic
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from app.services.external_execution import ExternalExecution

gate = RLock()
fenced_until = 0.0


@dataclass(frozen=True)
class ProbeBounds:
    deadline: float
    duration: float
    methods: dict[str, str]
    cancelled: Callable[[], bool]
    external: "ExternalExecution | None" = None


probe_bounds: ContextVar[ProbeBounds | None] = ContextVar("probe_bounds", default=None)


def quarantined() -> bool:
    return monotonic() < fenced_until

# Applies only to HTTP-approved individual runs. Campaigns carry ProbeBounds.
enrolled_run: ContextVar[bool] = ContextVar("enrolled_run", default=False)
