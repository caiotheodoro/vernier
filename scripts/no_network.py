"""Refuse and count every attempt to open a connection (`docs/DECISIONS.md` D195).

The dry runs of the Hub upload path say that they sent nothing. Until D195 that was a constant
written into their record. Inside `refused()` it is a measurement: name resolution and every
socket connect raise `NetworkRefused`, and each attempt is counted, so a code path that reaches
for the network fails where it does and the count in the record is the count that was seen.

What it covers: `socket.getaddrinfo`, `socket.create_connection` and the `connect` and
`connect_ex` of every `socket.socket`, which is where `urllib`, `http.client`, `requests` and
`httpx` (the transport under `huggingface_hub`) all end. What it does not cover: a subprocess,
and a library that opens sockets through its own extension module without `socket.socket`.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any


class NetworkRefused(OSError):
    """Raised in place of a connection inside `refused()`."""


class Attempts:
    def __init__(self) -> None:
        self.seen: list[str] = []

    @property
    def count(self) -> int:
        return len(self.seen)


@contextmanager
def refused() -> Iterator[Attempts]:
    attempts = Attempts()

    def stop(what: str) -> Any:
        def refuse(*args: Any, **kwargs: Any) -> Any:
            # A socket's own first argument is itself; the address follows it.
            address = args[1] if what.startswith("socket.socket.") and len(args) > 1 else (args[0] if args else None)
            attempts.seen.append(f"{what} {address!r}")
            raise NetworkRefused(f"no network inside a dry run: {what} {address!r}")

        return refuse

    saved = {
        (socket, "getaddrinfo"): socket.getaddrinfo,
        (socket, "create_connection"): socket.create_connection,
        (socket.socket, "connect"): socket.socket.connect,
        (socket.socket, "connect_ex"): socket.socket.connect_ex,
    }
    for (owner, name) in saved:
        prefix = "socket.socket." if owner is socket.socket else "socket."
        setattr(owner, name, stop(prefix + name))
    try:
        yield attempts
    finally:
        for (owner, name), original in saved.items():
            setattr(owner, name, original)
