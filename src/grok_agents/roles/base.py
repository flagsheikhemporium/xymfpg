# free signals: https://194-242-56-10.sslip.io/m/gh
"""The Role protocol.

Three declarations and a boundary. The boundary is mandatory: a role that
cannot say what it must never do has no business running inside this desk, so
the class refuses to be created without one.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from ..models import Lead, Message


@dataclass(slots=True)
class Context:
    """Everything a role is allowed to see. Read-only by construction."""

    lead: Lead | None = None
    messages: tuple[Message, ...] = ()
    sources: Mapping[str, Any] = field(default_factory=dict)
    params: Mapping[str, Any] = field(default_factory=dict)
    now: float = 0.0

    def source(self, name: str) -> Any:
        try:
            return self.sources[name]
        except KeyError as exc:  # pragma: no cover - misconfiguration
            raise LookupError(f"role asked for source {name!r}, which is not wired") from exc

    def require_lead(self) -> Lead:
        if self.lead is None:
            raise ValueError("this role needs a lead in its context")
        return self.lead


@runtime_checkable
class Role(Protocol):
    """What every role on the desk declares."""

    name: str
    owns: str  # what this role is responsible for
    good: str  # what a good output looks like
    boundary: str  # what it must never do

    def run(self, ctx: Context) -> list[Message]: ...


class MissingBoundary(TypeError):
    """A role class was declared without a charter or without a boundary."""


class BaseRole:
    """Base for the concrete roles. Enforces the charter at class-creation time."""

    name: str = ""
    owns: str = ""
    good: str = ""
    boundary: str = ""

    #: Every charter ends with this heading; the text under it is the boundary.
    STOP_HEADING = "WHERE YOU STOP"

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        if getattr(cls, "abstract", False):
            return
        for attribute in ("name", "owns", "good", "boundary"):
            value = getattr(cls, attribute, "")
            if not isinstance(value, str) or not value.strip():
                raise MissingBoundary(
                    f"{cls.__name__} declares no {attribute!r}. "
                    "A role without a boundary does not run on this desk."
                )
        if cls.STOP_HEADING not in cls.boundary:
            raise MissingBoundary(
                f"{cls.__name__}.boundary must contain a {cls.STOP_HEADING!r} block "
                "that spells out what the role must never do."
            )

    def charter(self) -> str:
        return (
            f"{self.name}\n"
            f"OWNS: {self.owns}\n"
            f"GOOD: {self.good}\n"
            f"{self.boundary}"
        )

    def run(self, ctx: Context) -> list[Message]:  # pragma: no cover - abstract
        raise NotImplementedError
