"""Streaming-Leser für MBOX-Dateien (nur lesend, ein Nachrichtenpuffer im Speicher)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

_FROM_LINE = re.compile(
    rb"^From \S+\s+\S{3}\s+\S{3}\s+\d{1,2}\s+\d\d:\d\d:\d\d\s+(?:[+-]\d{4}\s+)?\d{4}\s*$"
)
_ESCAPED = re.compile(rb"(?m)^>(>*From )")


def iter_mbox(path: str | Path) -> Iterator[tuple[int, bytes]]:
    """Liefert (Byte-Offset, Rohbytes) je Nachricht. ``>From``-Escapes werden aufgelöst."""
    buf: list[bytes] = []
    start = 0
    pos = 0
    with open(path, "rb") as f:
        for line in f:
            if _FROM_LINE.match(line):
                if buf and any(b.strip() for b in buf):
                    yield start, _ESCAPED.sub(rb"\1", b"".join(buf))
                buf = []
                start = pos
            else:
                buf.append(line)
            pos += len(line)
    if buf and any(b.strip() for b in buf):
        yield start, _ESCAPED.sub(rb"\1", b"".join(buf))
