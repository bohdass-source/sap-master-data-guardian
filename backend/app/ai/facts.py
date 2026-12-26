"""Builds the limited, verified context that a generated text may rely on.

Facts come from the database only: the stored issue, the rule version that fired and counts of
dependent records. Free-text values of the affected record are not included, so instructions hidden
in imported data do not reach a language model.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from app.domain.catalog import CATALOG, pii_fields
from app.domain.dataset_view import is_blank
from app.domain.enums import EntityType
from app.schemas.ai import Fact

# child entity, reference field -> parent. Used to count what hangs below a record.
CHILDREN: dict[EntityType, tuple[tuple[EntityType, str], ...]] = {
    parent: tuple(
        (child, ref.name) for child, d in CATALOG.items() for ref in d.references if ref.ref == parent
    )
    for parent in EntityType
}

_UNSAFE = re.compile(r"[^\w .,;:/()+%•=-]", re.UNICODE)
MAX_FACT_LENGTH = 200


@dataclass(slots=True)
class FactSheet:
    facts: list[Fact] = field(default_factory=list)
    masked_fields: set[str] = field(default_factory=set)
    # Business keys and imported values. Replaced by placeholders before data leaves the machine.
    sensitive: list[str] = field(default_factory=list)

    def add(self, label: str, value: object, source: str) -> str:
        fact_id = f"F{len(self.facts) + 1}"
        self.facts.append(Fact(id=fact_id, label=label, value=clean(value), source=clean(source)))
        return fact_id

    def protect(self, value: object) -> None:
        text = clean(value)
        if len(text) > 2 and text not in self.sensitive:
            self.sensitive.append(text)

    def pseudonymize(self, text: str) -> str:
        # Longest first, so that a key that contains another key is replaced as a whole.
        for value in sorted(self.sensitive, key=len, reverse=True):
            text = text.replace(value, self._alias(value))
        return text

    def restore(self, text: str) -> str:
        for value in self.sensitive:
            text = text.replace(self._alias(value), value)
        return text

    def _alias(self, value: str) -> str:
        return f"(Kennung-{self.sensitive.index(value) + 1})"

    @property
    def ids(self) -> set[str]:
        return {f.id for f in self.facts}


def clean(value: object) -> str:
    """One line, limited length, no markup: a fact is data and must not look like an instruction."""
    text = " ".join(_UNSAFE.sub(" ", str(value)).split())
    return text if len(text) <= MAX_FACT_LENGTH else text[: MAX_FACT_LENGTH - 1] + "…"


_EMAIL = re.compile(r"[^\s@]+@[^\s@]+")
_PHONE = re.compile(r"(?<!\w)(?:\+|00?)\d[\d /-]{6,}\d")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}(?: ?[A-Z0-9]{1,3})?\b")


def redact_question(text: str) -> str:
    """Remove obvious personal data a user may have typed into the free-text question."""
    for pattern, label in ((_EMAIL, "[E-Mail]"), (_IBAN, "[IBAN]"), (_PHONE, "[Telefon]")):
        text = pattern.sub(label, text)
    return " ".join(text.split())


def filled_state(entity_type: EntityType, record: Mapping[str, Any]) -> tuple[list[str], list[str]]:
    """German labels of (filled, empty) fields. Says what exists without revealing a value."""
    filled: list[str] = []
    empty: list[str] = []
    for definition in CATALOG[entity_type].fields:
        (empty if is_blank(record.get(definition.name)) else filled).append(definition.label_de)
    return filled, empty


def masked_labels(entity_type: EntityType, record: Mapping[str, Any]) -> Iterable[str]:
    """Personal fields that hold a value and are therefore withheld from the model."""
    hidden = pii_fields(entity_type)
    return (
        f.label_de
        for f in CATALOG[entity_type].fields
        if f.name in hidden and not is_blank(record.get(f.name))
    )
