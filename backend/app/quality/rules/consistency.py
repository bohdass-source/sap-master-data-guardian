"""Consistency: DQ-007, DQ-011, DQ-015."""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from datetime import date
from heapq import heappop, heappush
from typing import Any

from app.domain.catalog import CATALOG
from app.domain.dataset_view import Record, is_blank
from app.domain.enums import EntityType, RuleCategory, Severity
from app.quality.intervals import Interval, interval_of, overlapping_groups
from app.quality.rules.common import E, RuleConfig, config, key_list, key_of, rule, title
from app.quality.rules.references import MARKET_OBJECTS
from app.quality.types import Finding, RuleContext

# --- DQ-007 ---------------------------------------------------------------------------------------

# One finding per pair is wanted, but 1,000 contracts on one installation would be 499,500 pairs.
MAX_PAIRS_PER_CONTRACT = 25


class ContractOverlapConfig(RuleConfig):
    allow_same_day_change: bool = False


def check_contract_overlap(ctx: RuleContext) -> Iterator[Finding]:
    same_day_allowed = config(ctx, ContractOverlapConfig).allow_same_day_change
    for installation, contracts in ctx.view.group_by(E.CONTRACT, "installation_number").items():
        if ctx.view.exists(E.INSTALLATION, installation):
            yield from _overlaps(str(installation), contracts, same_day_allowed)


def _overlaps(installation: str, contracts: Any, same_day_allowed: bool) -> Iterator[Finding]:
    """Sweep by start date; `active` holds the earlier contracts that have not ended yet."""
    ranges: list[tuple[date, str, Interval]] = sorted(
        (interval[0], key_of(E.CONTRACT, c), interval) for c in contracts if (interval := interval_of(c))
    )
    active: list[tuple[date, str]] = []
    for start, key, (_, end) in ranges:
        while active and (active[0][0] < start or (same_day_allowed and active[0][0] == start)):
            heappop(active)
        reported = active[:MAX_PAIRS_PER_CONTRACT]
        hidden = len(active) - len(reported)
        for other_end, other in sorted(reported, key=lambda item: item[1]):
            more = f" Insgesamt überschneiden sich {len(active)} frühere Verträge." if hidden else ""
            yield Finding(
                entity_type=E.CONTRACT,
                entity_id=key,
                field="valid_from",
                discriminator=other,
                description=f"{title(E.CONTRACT, key)}: Die Laufzeit überschneidet sich mit Vertrag {other} "
                f"an derselben Anlage {installation}.{more}",
                evidence={
                    "other_record": other,
                    "installation": installation,
                    "overlap_from": start.isoformat(),
                    "overlap_to": _end(min(end, other_end)),
                    "further_overlaps_not_listed": hidden,
                },
            )
        heappush(active, (end, key))


def _end(value: date) -> str | None:
    return None if value == date.max else value.isoformat()


# --- DQ-011 ---------------------------------------------------------------------------------------


class DeviceConsistencyConfig(RuleConfig):
    check_serial_reuse: bool = True
    # SAP assigns one device to two installations when Marktlokation and Messlokation are kept apart.
    ignore_same_location: bool = True
    check_location_match: bool = True


def check_devices(ctx: RuleContext) -> Iterator[Finding]:
    cfg = config(ctx, DeviceConsistencyConfig)
    if cfg.check_serial_reuse:
        yield from _reused_serials(ctx, cfg.ignore_same_location)
    if cfg.check_location_match:
        yield from _location_mismatch(ctx)


def _reused_serials(ctx: RuleContext, ignore_same_location: bool) -> Iterator[Finding]:
    groups: dict[tuple[str, str], list[Record]] = defaultdict(list)
    for device in ctx.view.all(E.DEVICE):
        serial, device_type = device.get("serial_number"), device.get("device_type")
        if not is_blank(serial) and not is_blank(device_type):
            groups[str(serial).strip(), str(device_type).strip()].append(device)
    for group in groups.values():
        for cluster in overlapping_groups(group, "device_number"):
            keys = [key_of(E.DEVICE, d) for d in cluster]
            for position, key in enumerate(keys[1:], start=1):
                if ignore_same_location and _further_installation(cluster[position], cluster[:position]):
                    continue
                others = [k for k in keys if k != key]
                yield Finding(
                    entity_type=E.DEVICE,
                    entity_id=key,
                    field="serial_number",
                    description=f"{title(E.DEVICE, key)}: Serialnummer und Gerätetyp kommen im selben "
                    f"Zeitraum auch bei {key_list(others)} vor.",
                    evidence={"other_records": others[:20], "group_size": len(keys)},
                )


def _further_installation(device: Record, earlier: Sequence[Record]) -> bool:
    """True if the record only assigns a device that is already known at this location to one more
    installation."""
    location, installation = device.get("device_location_number"), device.get("installation_number")
    if is_blank(location) or is_blank(installation):
        return False
    same_place = [
        d.get("installation_number") for d in earlier if d.get("device_location_number") == location
    ]
    return bool(same_place) and all(not is_blank(i) and i != installation for i in same_place)


def _location_mismatch(ctx: RuleContext) -> Iterator[Finding]:
    view = ctx.view
    for device in view.all(E.DEVICE):
        location = view.get(E.DEVICE_LOCATION, device.get("device_location_number"))
        installation = view.get(E.INSTALLATION, device.get("installation_number"))
        premise = view.get(E.PREMISE, installation.get("premise_number")) if installation else None
        if location is None or premise is None:
            continue
        at_location = location.get("connection_object_number")
        at_premise = premise.get("connection_object_number")
        if not (
            view.exists(E.CONNECTION_OBJECT, at_location) and view.exists(E.CONNECTION_OBJECT, at_premise)
        ):
            continue
        if at_location != at_premise:
            key = key_of(E.DEVICE, device)
            yield Finding(
                entity_type=E.DEVICE,
                entity_id=key,
                field="device_location_number",
                description=f"{title(E.DEVICE, key)}: Der Geräteplatz gehört zum Anschlussobjekt "
                f"{at_location}, die Anlage dagegen zum Anschlussobjekt {at_premise}.",
                evidence={
                    "connection_object_of_location": at_location,
                    "connection_object_of_installation": at_premise,
                },
            )


# --- DQ-015 ---------------------------------------------------------------------------------------


def check_divisions(ctx: RuleContext) -> Iterator[Finding]:
    view = ctx.view
    for child_type in (E.CONTRACT, E.DEVICE, E.POINT_OF_DELIVERY):
        for child in view.all(child_type):
            parent = view.get(E.INSTALLATION, child.get("installation_number"))
            if parent is not None and _conflict(child, parent):
                key, parent_key = key_of(child_type, child), key_of(E.INSTALLATION, parent)
                yield Finding(
                    entity_type=child_type,
                    entity_id=key,
                    field="division",
                    discriminator=E.INSTALLATION.value,
                    description=f"{title(child_type, key)}: Die Sparte {child['division']} passt nicht zur "
                    f"Sparte {parent['division']} der Anlage {parent_key}.",
                    evidence={
                        "division": child["division"],
                        "parent_entity": E.INSTALLATION.value,
                        "parent": parent_key,
                        "parent_division": parent["division"],
                    },
                )
    for assignment in view.all(E.LOCATION_ASSIGNMENT):
        yield from _assignment_conflict(
            ctx,
            E.LOCATION_ASSIGNMENT,
            assignment,
            (E.MARKET_LOCATION, assignment.get("malo_key")),
            (E.METERING_LOCATION, assignment.get("melo_key")),
        )
    for assignment in view.all(E.POD_ASSIGNMENT):
        if target := MARKET_OBJECTS.get(str(assignment.get("market_object_type") or "").strip()):
            yield from _assignment_conflict(
                ctx,
                E.POD_ASSIGNMENT,
                assignment,
                (E.POINT_OF_DELIVERY, assignment.get("pod_key")),
                (target, assignment.get("market_object_key")),
            )


def _conflict(a: Record, b: Record) -> bool:
    left, right = a.get("division"), b.get("division")
    return not is_blank(left) and not is_blank(right) and left != right


def _assignment_conflict(
    ctx: RuleContext,
    entity_type: EntityType,
    assignment: Record,
    left: tuple[EntityType, Any],
    right: tuple[EntityType, Any],
) -> Iterator[Finding]:
    a, b = ctx.view.get(*left), ctx.view.get(*right)
    if a is None or b is None or not _conflict(a, b):
        return
    key = key_of(entity_type, assignment)
    yield Finding(
        entity_type=entity_type,
        entity_id=key,
        description=f"{title(entity_type, key)} verbindet Objekte verschiedener Sparten: "
        f"{CATALOG[left[0]].label_de} {left[1]} ({a['division']}) und "
        f"{CATALOG[right[0]].label_de} {right[1]} ({b['division']}).",
        evidence={
            "left_entity": left[0].value,
            "left": left[1],
            "left_division": a["division"],
            "right_entity": right[0].value,
            "right": right[1],
            "right_division": b["division"],
        },
    )


SPECS = (
    rule(
        "DQ-007",
        "Überlappende Verträge je Anlage",
        category=RuleCategory.CONSISTENCY,
        severity=Severity.HIGH,
        entity_types=[E.CONTRACT],
        description_de="Laut SAP-Hilfe kann es zu einer Anlage zu jedem Zeitpunkt nur einen Vertrag geben. "
        "Die Regel meldet jedes Paar von Verträgen derselben Anlage mit überlappender Laufzeit. Beide "
        "Grenztage zählen mit, ein leeres Ende bedeutet unbefristet. Gemeldet wird der Vertrag mit dem "
        "späteren Beginn. Typische Ursachen: Der alte Vertrag wurde bei Auszug oder Lieferantenwechsel "
        "nicht beendet, oder ein Vertrag wurde doppelt angelegt. Endet ein Vertrag im Quellsystem am Tag "
        "des Folgevertrags, erlaubt „allow_same_day_change“ diesen gemeinsamen Tag.",
        guidance_de="Prüfen, welcher Vertrag gilt, und den anderen beenden oder den Beginn berichtigen.",
        check=check_contract_overlap,
        config_model=ContractOverlapConfig,
    ),
    rule(
        "DQ-011",
        "Widersprüche bei Geräten",
        category=RuleCategory.CONSISTENCY,
        severity=Severity.MEDIUM,
        entity_types=[E.DEVICE],
        description_de="Meldet Geräte, deren Kombination aus Serialnummer und Gerätetyp im selben Zeitraum "
        "mehrfach vorkommt, und Geräte, deren Geräteplatz zu einem anderen Anschlussobjekt gehört als ihre "
        "Anlage. Datensätze am selben Geräteplatz mit verschiedenen Anlagen gelten als ein Gerät, das "
        "mehreren Anlagen zugeordnet ist, und werden nicht gemeldet. Alle Teile sind einzeln einstellbar.",
        guidance_de="Geräteeinbau vor Ort oder anhand des Einbaubelegs prüfen und Serialnummer oder "
        "Geräteplatz berichtigen.",
        check=check_devices,
        config_model=DeviceConsistencyConfig,
    ),
    rule(
        "DQ-015",
        "Widersprüchliche Sparten",
        category=RuleCategory.CONSISTENCY,
        severity=Severity.HIGH,
        entity_types=[
            E.CONTRACT,
            E.DEVICE,
            E.POINT_OF_DELIVERY,
            E.LOCATION_ASSIGNMENT,
            E.POD_ASSIGNMENT,
        ],
        description_de="Vergleicht die Sparte (Strom oder Gas) von Verträgen, Geräten und Zählpunkten mit "
        "der Sparte ihrer Anlage sowie die Sparten der beiden Seiten jeder Zuordnung. Leere Sparten "
        "werden nicht verglichen.",
        guidance_de="Klären, ob die Sparte oder die Zuordnung falsch ist, und den Fehler dort beheben.",
        check=check_divisions,
    ),
)
