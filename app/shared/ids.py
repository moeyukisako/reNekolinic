from __future__ import annotations

import secrets
import time
from uuid import UUID


def uuid7() -> UUID:
    """Create a sortable RFC 9562 version 7 UUID without third-party code."""
    timestamp_ms = time.time_ns() // 1_000_000
    if timestamp_ms >= 1 << 48:
        raise OverflowError("UUIDv7 millisecond timestamp is out of range")
    value = timestamp_ms << 80
    value |= 0x7 << 76
    value |= secrets.randbits(76)
    value &= ~(0x3 << 62)
    value |= 0x2 << 62
    return UUID(int=value)