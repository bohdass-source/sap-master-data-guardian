"""Validity intervals: both ends inclusive, an open end lasts forever."""

from collections.abc import Iterator, Sequence
from datetime import date

from app.domain.dataset_view import Record

type Interval = tuple[date, date]


def interval_of(record: Record, *, open_start: bool = False) -> Interval | None:
    """None when the range is unusable: end before start, or no start unless `open_start`."""
    start, end = record.get("valid_from"), record.get("valid_to")
    if start is None and not open_start:
        return None
    interval = (start or date.min, end or date.max)
    return interval if interval[0] <= interval[1] else None


def has_reversed_range(record: Record) -> bool:
    start, end = record.get("valid_from"), record.get("valid_to")
    return start is not None and end is not None and end < start


def overlapping_groups(records: Sequence[Record], key: str) -> Iterator[list[Record]]:
    """Groups of at least two records connected by overlapping validity, each sorted by key.

    Sort and sweep: O(n log n). Records with an unusable range are left out.
    """
    usable = [(i, r) for r in records if (i := interval_of(r, open_start=True))]
    usable.sort(key=lambda item: (item[0], item[1][key]))
    group: list[Record] = []
    latest_end = date.min
    for (start, end), record in usable:
        if group and start > latest_end:
            if len(group) > 1:
                yield sorted(group, key=lambda r: str(r[key]))
            group = []
        latest_end = max(latest_end, end) if group else end
        group.append(record)
    if len(group) > 1:
        yield sorted(group, key=lambda r: str(r[key]))
