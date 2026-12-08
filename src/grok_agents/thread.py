"""The lead thread: one ledger per lead, with the address checked by machine.

A one-character difference between the address the scout found and the address
the reporter prints is the most expensive failure in this stack. It is caught
here, by comparison, not by a human eye.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from .models import Message, Stage, Verdict

#: Stages a thread must contain before a brief may be emitted, unless the
#: auditor rejected it (a REJECT is terminal).
REQUIRED_STAGES: tuple[Stage, ...] = (
    Stage.SCAN,
    Stage.AUDIT,
    Stage.FLOW,
    Stage.SOCIAL,
    Stage.REPORT,
)


class ThreadError(Exception):
    """Base class for every way a thread can be inconsistent."""


class LeadMismatch(ThreadError):
    """A message from a different lead was appended to this thread."""


class AddressMismatch(ThreadError):
    """Two messages in one thread disagree about the contract address."""


class IncompleteThread(ThreadError):
    """A stage is missing, so the thread is not reportable."""


class Thread:
    """An append-only ledger of messages about a single lead."""

    def __init__(self, lead_id: str, address: str) -> None:
        if not lead_id or not address:
            raise ValueError("a thread needs both a lead_id and an address")
        self.lead_id = lead_id
        self.address = address
        self._messages: list[Message] = []

    @classmethod
    def from_messages(cls, messages: Sequence[Message]) -> Thread:
        """Rebuild a thread from storage, re-running every check on the way in."""
        if not messages:
            raise ValueError("cannot rebuild a thread from zero messages")
        first = messages[0]
        thread = cls(first.lead_id, first.address)
        for message in messages:
            thread.append(message)
        return thread

    @property
    def messages(self) -> tuple[Message, ...]:
        return tuple(self._messages)

    @property
    def stages(self) -> tuple[Stage, ...]:
        return tuple(m.stage for m in self._messages)

    def append(self, message: Message) -> Message:
        """Append one message. Raises if it belongs elsewhere or names another address."""
        if message.lead_id != self.lead_id:
            raise LeadMismatch(
                f"message belongs to lead {message.lead_id!r}, "
                f"this thread is lead {self.lead_id!r}"
            )
        if message.address != self.address:
            raise AddressMismatch(
                f"address drift in lead {self.lead_id} at stage {message.stage.value}:\n"
                f"  thread:  {self.address}\n"
                f"  message: {message.address}\n"
                f"  ({_diff_hint(self.address, message.address)})"
            )
        self._messages.append(message)
        return message

    def extend(self, messages: Iterable[Message]) -> None:
        for message in messages:
            self.append(message)

    def clearance_verdict(self) -> Verdict | None:
        """The auditor's verdict, or None if the auditor has not spoken yet."""
        for message in self._messages:
            if message.stage is Stage.AUDIT:
                raw = message.payload.get("verdict")
                return Verdict(raw) if raw is not None else None
        return None

    def is_terminal(self) -> bool:
        """True when the auditor rejected: no further stage may run."""
        return self.clearance_verdict() is Verdict.REJECT

    def missing_stages(self) -> tuple[Stage, ...]:
        if self.is_terminal():
            return ()
        present = set(self.stages)
        return tuple(stage for stage in REQUIRED_STAGES if stage not in present)

    def assert_complete(self) -> None:
        """Raise if any stage is missing. A rejected thread is complete by definition."""
        missing = self.missing_stages()
        if missing:
            raise IncompleteThread(
                f"lead {self.lead_id} is missing "
                f"{', '.join(stage.value for stage in missing)}; "
                f"present: {', '.join(stage.value for stage in self.stages) or '(none)'}"
            )


def assert_address_consistent(lead_id: str, messages: Sequence[Message]) -> None:
    """Raise if any message in this thread carries a different address.

    A one-character difference is the most expensive failure in this stack;
    catch it by comparison, not by a human eye.

    Runs before any report is emitted. Non-negotiable.
    """
    scoped = [m for m in messages if m.lead_id == lead_id]
    if not scoped:
        raise LeadMismatch(f"no messages found for lead {lead_id!r}")
    reference = scoped[0].address
    for message in scoped[1:]:
        if message.address != reference:
            raise AddressMismatch(
                f"address drift in lead {lead_id} at stage {message.stage.value}:\n"
                f"  first seen: {reference}\n"
                f"  now:        {message.address}\n"
                f"  ({_diff_hint(reference, message.address)})"
            )


def _diff_hint(a: str, b: str) -> str:
    """Point at the first differing character, because eyes skip over it."""
    if len(a) != len(b):
        return f"different length: {len(a)} vs {len(b)}"
    for i, (ca, cb) in enumerate(zip(a, b, strict=True)):
        if ca != cb:
            return f"first difference at index {i}: {ca!r} vs {cb!r}"
    return "identical"
