"""An append-only, hash-chained log of what the labelling CLI did during a manifest pass.

One file per rater, `<label store>/<rater>/audit.jsonl`, one JSON object per line. Every event
carries its sequence number, the hash of the event before it, and its own hash, so removing,
reordering or rewriting a line breaks every hash after it. The log records *that* a frame was
shown and *that* a label was written -- frame identity, time, and the SHA-256 of the pass file
after the write -- and never *what* the answer was: an event carrying any answer field is
refused here, not by convention at the call site.

What the chain is and is not. It is tamper-*evident* against edits made without recomputing it,
and it ties the label file's bytes to the run that wrote them. It is not a signature: someone
who rewrites the label file and recomputes every hash produces a chain that verifies. It makes
a careless or accidental change visible; it does not prove a human sat at the keyboard.

Same constraint as the rest of this package: no import of `vernier.judges`, directly or
transitively, and no read path to judge output.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

AUDIT_LOG_NAME = "audit.jsonl"
GENESIS = "0" * 64

# `HumanLabel`'s answer fields. None may appear as a key of an audit event.
ANSWER_FIELDS: frozenset[str] = frozenset(
    {"hands_visible", "manipulation", "edge_case", "difficulty", "note", "notes"}
)

_CHAIN_FIELDS = ("seq", "prev", "hash")


class AuditLogError(RuntimeError):
    """The audit log is unreadable, its chain does not verify, or an event may not be written."""


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str | None:
    """The file's SHA-256, or `None` if there is no such file."""
    return sha256_bytes(path.read_bytes()) if path.is_file() else None


def _event_hash(event: dict[str, Any]) -> str:
    body = {key: value for key, value in event.items() if key != "hash"}
    return sha256_bytes(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())


def chain_problems(events: list[dict[str, Any]]) -> list[str]:
    """Every way `events` fails to be an intact chain. Empty means it verifies."""
    problems: list[str] = []
    prev = GENESIS
    for index, event in enumerate(events):
        where = f"event {index}"
        if event.get("seq") != index:
            problems.append(f"{where}: seq is {event.get('seq')!r}, expected {index}")
        if event.get("prev") != prev:
            problems.append(f"{where}: does not chain to the event before it")
        if event.get("hash") != _event_hash(event):
            problems.append(f"{where}: content does not match its recorded hash")
        leaked = sorted(set(event) & ANSWER_FIELDS)
        if leaked:
            problems.append(f"{where}: carries answer field(s) {leaked}")
        prev = str(event.get("hash"))
    return problems


class AuditLog:
    """The audit log of one rater's label store directory."""

    def __init__(self, store_dir: Path) -> None:
        self.path = store_dir / AUDIT_LOG_NAME

    def read(self) -> list[dict[str, Any]]:
        """Every event, in file order. Raises `AuditLogError` on a line that is not a JSON
        object -- including a final line cut short by a crash, which is reported, not skipped."""
        if not self.path.is_file():
            return []
        events: list[dict[str, Any]] = []
        for number, line in enumerate(self.path.read_text().splitlines(), start=1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AuditLogError(f"{self.path}:{number} is not valid JSON ({exc.msg})") from exc
            if not isinstance(event, dict):
                raise AuditLogError(f"{self.path}:{number} is not a JSON object")
            events.append(event)
        return events

    def read_verified(self) -> list[dict[str, Any]]:
        """`read()`, raising `AuditLogError` unless the chain verifies."""
        events = self.read()
        problems = chain_problems(events)
        if problems:
            raise AuditLogError(f"{self.path} does not verify: " + "; ".join(problems[:3]))
        return events

    def append(self, kind: str, at: str, **fields: Any) -> dict[str, Any]:
        """Append one event and return it. Verifies the existing chain first, so a log that has
        been tampered with is never extended into one that looks continuous."""
        leaked = sorted(set(fields) & ANSWER_FIELDS)
        if leaked:
            raise AuditLogError(f"an audit event may not carry answer field(s) {leaked}")
        clash = sorted(set(fields) & {*_CHAIN_FIELDS, "event", "at"})
        if clash:
            raise AuditLogError(f"audit event field(s) {clash} are reserved")
        events = self.read_verified()
        event: dict[str, Any] = {
            "seq": len(events),
            "prev": events[-1]["hash"] if events else GENESIS,
            "event": kind,
            "at": at,
            **fields,
        }
        event["hash"] = _event_hash(event)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as handle:
            handle.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        return event
