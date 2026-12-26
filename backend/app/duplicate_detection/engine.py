"""Finds candidate pairs of possible duplicates. A person decides; nothing is merged here."""

from dataclasses import dataclass

from app.domain.dataset_view import DatasetView
from app.domain.enums import EntityType, MatchMethod
from app.duplicate_detection import scoring
from app.duplicate_detection.blocking import BlockingKind, candidate_pairs
from app.duplicate_detection.scoring import FieldMatch, PreparedRecord
from app.duplicate_detection.semantic import SemanticMatcher
from app.quality.types import DuplicatePair


@dataclass(frozen=True, slots=True)
class DuplicateOptions:
    """Thresholds are similarities from 0 to 100. Set through the configuration of rule DQ-002."""

    min_score: float = 75.0
    name_threshold: float = 85.0
    street_threshold: float = 85.0
    include_connection_objects: bool = True
    min_address_score: float = 90.0
    max_block_size: int = 100
    max_pairs: int = 250_000
    semantic_threshold: float = 85.0


@dataclass(frozen=True, slots=True)
class DuplicateResult:
    pairs: tuple[DuplicatePair, ...]
    notes: tuple[str, ...]


def _join(*parts: str) -> str:
    """All parts are needed, otherwise the record has no key of this kind."""
    return "|".join(parts) if all(parts) else ""


def _given_name_initial(record: PreparedRecord) -> str:
    return record.first_name[:1]


# From most to least specific, see blocking.candidate_pairs.
_PARTNER_KINDS: tuple[BlockingKind[PreparedRecord], ...] = (
    BlockingKind("gleiche E-Mail", lambda r: r.email, lambda r: r.name_phonetics),
    BlockingKind("gleiches Telefon", lambda r: r.phone, lambda r: r.name_phonetics),
    BlockingKind(
        "gleiche Straße und Hausnummer mit gleicher PLZ",
        lambda r: _join(r.postal_code, *r.address),
        lambda r: r.name_phonetics,
    ),
    BlockingKind(
        "ähnlich klingender Name und gleiche PLZ",
        lambda r: _join(r.name_phonetics, r.postal_code),
        lambda r: r.address[0],
    ),
    BlockingKind(
        "ähnlich klingender Name und ähnlich klingende Straße",
        lambda r: _join(r.name_phonetics, r.street_phonetics),
        lambda r: r.address[1] + _given_name_initial(r),
    ),
    BlockingKind(
        "gleiche PLZ, Hausnummer und ähnlich klingende Straße",
        lambda r: _join(r.postal_code, r.address[1], r.street_phonetics),
        lambda r: r.name_phonetics[:2],
    ),
)
_ADDRESS_KINDS: tuple[BlockingKind[PreparedRecord], ...] = (
    BlockingKind(
        "gleiche PLZ, Straße und Hausnummer",
        lambda r: _join(r.postal_code, *r.address),
        lambda r: r.city,
    ),
    BlockingKind(
        "gleicher Ort und Hausnummer, ähnlich klingende Straße",
        lambda r: _join(r.city, r.address[1], r.street_phonetics),
        lambda r: r.address[0],
    ),
    BlockingKind(
        "gleiche PLZ und Hausnummer",
        lambda r: _join(r.postal_code, r.address[1]),
        lambda r: r.address[0][:2],
    ),
)


def find_duplicates(
    view: DatasetView, options: DuplicateOptions, semantic: SemanticMatcher | None = None
) -> DuplicateResult:
    pairs, notes = _find_partners(view, options, semantic)
    if options.include_connection_objects:
        address_pairs, address_notes = _find_connection_objects(view, options)
        pairs += address_pairs
        notes += address_notes
    return DuplicateResult(tuple(pairs), tuple(notes))


def _prepare(view: DatasetView, entity_type: EntityType) -> list[PreparedRecord]:
    records = [PreparedRecord(entity_type, r) for r in view.all(entity_type)]
    return sorted(records, key=lambda r: r.key)


def _find_partners(
    view: DatasetView, options: DuplicateOptions, semantic: SemanticMatcher | None
) -> tuple[list[DuplicatePair], list[str]]:
    records = _prepare(view, EntityType.BUSINESS_PARTNER)
    blocked = candidate_pairs(
        records,
        _PARTNER_KINDS,
        max_block_size=options.max_block_size,
        max_pairs=options.max_pairs,
        group_de="Geschäftspartner",
    )
    accepted: dict[tuple[int, int], dict[str, FieldMatch]] = {}
    undecided: dict[tuple[int, int], dict[str, FieldMatch]] = {}
    for i, j in blocked.pairs:
        fields = scoring.compare_partners(
            records[i],
            records[j],
            name_threshold=options.name_threshold,
            street_threshold=options.street_threshold,
        )
        if fields is None or not (scoring.address_matches(fields) or scoring.contact_matches(fields)):
            continue
        if scoring.names_match(fields):
            accepted[i, j] = fields
        elif semantic and "organization_name" in fields and fields["organization_name"].similarity:
            undecided[i, j] = fields
    if semantic and undecided:
        accepted |= _semantic_matches(records, undecided, semantic, options.semantic_threshold)

    pairs = []
    for (i, j), fields in sorted(accepted.items()):
        score = scoring.overall_score(fields, scoring.PARTNER_WEIGHTS)
        if score >= options.min_score:
            pairs.append(_pair(records[i], records[j], fields, score, blocked.pairs[i, j]))
    return pairs, list(blocked.notes)


def _semantic_matches(
    records: list[PreparedRecord],
    undecided: dict[tuple[int, int], dict[str, FieldMatch]],
    semantic: SemanticMatcher,
    threshold: float,
) -> dict[tuple[int, int], dict[str, FieldMatch]]:
    names = [
        (str(records[i].raw["organization_name"]), str(records[j].raw["organization_name"]))
        for i, j in undecided
    ]
    similarities = semantic.similarities(names)
    return {
        pair: fields
        | {"organization_name": FieldMatch(round(similarity, 1), MatchMethod.SEMANTIC, matched=True)}
        for (pair, fields), similarity in zip(undecided.items(), similarities, strict=True)
        if similarity >= threshold
    }


def _find_connection_objects(
    view: DatasetView, options: DuplicateOptions
) -> tuple[list[DuplicatePair], list[str]]:
    records = _prepare(view, EntityType.CONNECTION_OBJECT)
    blocked = candidate_pairs(
        records,
        _ADDRESS_KINDS,
        max_block_size=options.max_block_size,
        max_pairs=options.max_pairs,
        group_de="Anschlussobjekte",
    )
    pairs = []
    for (i, j), kinds in blocked.pairs.items():
        fields = scoring.compare_addresses(records[i], records[j], street_threshold=options.street_threshold)
        score = scoring.overall_score(fields, scoring.ADDRESS_WEIGHTS)
        if scoring.is_same_building(fields) and score >= options.min_address_score:
            pairs.append(_pair(records[i], records[j], fields, score, kinds))
    return pairs, list(blocked.notes)


def _pair(
    a: PreparedRecord,
    b: PreparedRecord,
    fields: dict[str, FieldMatch],
    score: float,
    kinds: tuple[str, ...],
) -> DuplicatePair:
    return DuplicatePair(
        entity_type=a.entity_type,
        key_a=a.key,
        key_b=b.key,
        score=score,
        method=scoring.overall_method(fields),
        components=scoring.components(a, b, fields),
        blocking_keys=kinds,
    )
