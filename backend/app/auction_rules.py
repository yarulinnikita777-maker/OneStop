from __future__ import annotations

from datetime import datetime, timedelta

SNIPING_WINDOW = timedelta(minutes=2)
SNIPING_EXTENSION = timedelta(minutes=2)
MAX_SNIPING_EXTENSIONS = 5


def extend_auction_if_needed(
    ends_at: datetime,
    now: datetime,
    extensions_used: int,
) -> tuple[datetime, int, bool]:
    """Extend a live auction for a late bid, with a strict lifetime cap."""
    if extensions_used < 0:
        raise ValueError("extensions_used cannot be negative")
    # SQLite may return timezone-naive timestamps even for timezone-aware columns.
    if ends_at.tzinfo is None and now.tzinfo is not None:
        ends_at = ends_at.replace(tzinfo=now.tzinfo)
    elif now.tzinfo is None and ends_at.tzinfo is not None:
        now = now.replace(tzinfo=ends_at.tzinfo)
    if ends_at - now <= SNIPING_WINDOW and extensions_used < MAX_SNIPING_EXTENSIONS:
        return ends_at + SNIPING_EXTENSION, extensions_used + 1, True
    return ends_at, extensions_used, False
