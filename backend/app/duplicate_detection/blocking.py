"""Blocking: compare only records that share at least one key, never everything with everything.

A key consists of a kind (shown to users) and a value (never leaves this module, because it may
contain personal data). Oversized blocks are divided by a second criterion; what is still too
large is skipped and reported in the notes.
"""

from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from itertools import combinations


@dataclass(frozen=True, slots=True)
class BlockingKind[T]:
    """`key` returns "" when the record has no value for this kind."""

    label_de: str
    key: Callable[[T], str]
    refine: Callable[[T], str]


@dataclass(frozen=True, slots=True)
class BlockedPairs:
    pairs: dict[tuple[int, int], tuple[str, ...]]  # positions (a < b) -> kinds that produced the pair
    notes: tuple[str, ...]


def candidate_pairs[T](
    items: Sequence[T],
    kinds: Iterable[BlockingKind[T]],
    *,
    max_block_size: int,
    max_pairs: int,
    group_de: str,
) -> BlockedPairs:
    """Pairs of positions in `items`. Order the kinds from most to least specific: when the total
    cap is reached, the remaining (less specific) pairs are dropped."""
    pairs: dict[tuple[int, int], list[str]] = {}
    notes: list[str] = []
    dropped = 0
    for kind in kinds:
        divided = skipped_blocks = skipped_records = 0
        for block in _group(range(len(items)), lambda i, k=kind: k.key(items[i])):  # type: ignore[misc]
            parts = [block]
            if len(block) > max_block_size:
                divided += 1
                parts = _group(block, lambda i, k=kind: k.refine(items[i]) or "?")  # type: ignore[misc]
            for part in parts:
                if len(part) > max_block_size:
                    skipped_blocks += 1
                    skipped_records += len(part)
                    continue
                for pair in combinations(part, 2):
                    if pair in pairs:
                        pairs[pair].append(kind.label_de)
                    elif len(pairs) < max_pairs:
                        pairs[pair] = [kind.label_de]
                    else:
                        dropped += 1
        if divided:
            notes.append(
                f"Dublettensuche {group_de}: {divided} Vergleichsgruppe(n) „{kind.label_de}“ mit mehr als "
                f"{max_block_size} Datensätzen wurden weiter unterteilt."
            )
        if skipped_blocks:
            notes.append(
                f"Dublettensuche {group_de}: {skipped_blocks} Vergleichsgruppe(n) „{kind.label_de}“ mit "
                f"zusammen {skipped_records} Datensätzen blieben zu groß und wurden nicht verglichen."
            )
    if dropped:
        notes.append(
            f"Dublettensuche {group_de}: Die Obergrenze von {max_pairs} Vergleichspaaren wurde erreicht; "
            f"{dropped} weitere Vergleiche entfielen."
        )
    return BlockedPairs({pair: tuple(labels) for pair, labels in sorted(pairs.items())}, tuple(notes))


def _group(positions: Iterable[int], key: Callable[[int], str]) -> list[list[int]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for position in positions:
        if value := key(position):
            groups[value].append(position)
    return [group for group in groups.values() if len(group) > 1]
