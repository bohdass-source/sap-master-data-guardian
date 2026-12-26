"""Normalised master data, one table per entity group.

References between entities are plain business keys WITHOUT foreign keys: imported data may
contain broken references, and finding them is the purpose of the application. Integrity that
the application itself guarantees (snapshot, source row, unique key per snapshot) is enforced.
Columns mirror app.domain.catalog; tests/unit/test_catalog.py keeps both in step.
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import BigInteger, ForeignKey, Identity, String, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.domain.catalog import CATALOG
from app.domain.enums import EntityType
from app.models.base import Base


def _s(length: int) -> Any:
    return mapped_column(String(length))


def _key() -> Any:
    return mapped_column(String(40))


def _ref() -> Any:
    return mapped_column(String(40), index=True)


class MasterRecord:
    """Columns every master data table has."""

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_record_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("source_records.id", ondelete="SET NULL"), index=True
    )

    @declared_attr
    def snapshot_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(ForeignKey("dataset_snapshots.id", ondelete="CASCADE"))

    @declared_attr.directive
    def __table_args__(cls) -> tuple[Any, ...]:
        key = CATALOG[EntityType(cls.__tablename__)].key  # type: ignore[attr-defined]
        return (UniqueConstraint("snapshot_id", key),)


class AddressMixin:
    street: Mapped[str | None] = _s(120)
    house_number: Mapped[str | None] = _s(20)
    postal_code: Mapped[str | None] = _s(20)
    city: Mapped[str | None] = _s(80)
    country: Mapped[str | None] = _s(2)


class ValidityMixin:
    valid_from: Mapped[date | None]
    valid_to: Mapped[date | None]


class ChangedMixin:
    changed_on: Mapped[date | None]


class DivisionMixin:
    division: Mapped[str | None] = _s(20)


class BusinessPartner(MasterRecord, AddressMixin, ChangedMixin, Base):
    __tablename__ = "business_partners"
    partner_number: Mapped[str] = _key()
    partner_type: Mapped[str | None] = _s(20)
    organization_name: Mapped[str | None] = _s(160)
    first_name: Mapped[str | None] = _s(80)
    last_name: Mapped[str | None] = _s(80)
    email: Mapped[str | None] = _s(160)
    phone: Mapped[str | None] = _s(40)


class ContractAccount(MasterRecord, ChangedMixin, Base):
    __tablename__ = "contract_accounts"
    account_number: Mapped[str] = _key()
    partner_number: Mapped[str | None] = _ref()
    account_category: Mapped[str | None] = _s(20)
    payment_terms: Mapped[str | None] = _s(20)
    dunning_procedure: Mapped[str | None] = _s(20)
    currency: Mapped[str | None] = _s(3)


class ConnectionObject(MasterRecord, AddressMixin, ChangedMixin, Base):
    __tablename__ = "connection_objects"
    connection_object_number: Mapped[str] = _key()


class Premise(MasterRecord, ChangedMixin, Base):
    __tablename__ = "premises"
    premise_number: Mapped[str] = _key()
    connection_object_number: Mapped[str | None] = _ref()
    floor: Mapped[str | None] = _s(20)
    location_note: Mapped[str | None] = _s(120)


class Installation(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "installations"
    installation_number: Mapped[str] = _key()
    premise_number: Mapped[str | None] = _ref()
    installation_type: Mapped[str | None] = _s(20)


class Contract(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "contracts"
    contract_number: Mapped[str] = _key()
    account_number: Mapped[str | None] = _ref()
    installation_number: Mapped[str | None] = _ref()


class DeviceLocation(MasterRecord, ChangedMixin, Base):
    __tablename__ = "device_locations"
    device_location_number: Mapped[str] = _key()
    connection_object_number: Mapped[str | None] = _ref()
    location_note: Mapped[str | None] = _s(120)


class Device(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "devices"
    device_number: Mapped[str] = _key()
    serial_number: Mapped[str | None] = _s(40)
    device_location_number: Mapped[str | None] = _ref()
    installation_number: Mapped[str | None] = _ref()
    device_type: Mapped[str | None] = _s(40)
    manufacturer: Mapped[str | None] = _s(80)
    register_count: Mapped[int | None]


class PointOfDelivery(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "points_of_delivery"
    pod_key: Mapped[str] = _key()
    external_id: Mapped[str | None] = _s(50)
    installation_number: Mapped[str | None] = _ref()


class MarketLocation(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "market_locations"
    malo_key: Mapped[str] = _key()
    # Not unique: duplicates are a possible finding (DQ-013), not an import error.
    malo_id: Mapped[str | None] = mapped_column(String(50), index=True)
    network_operator_code: Mapped[str | None] = _s(20)
    supplier_code: Mapped[str | None] = _s(20)


class MeteringLocation(MasterRecord, DivisionMixin, ValidityMixin, ChangedMixin, Base):
    __tablename__ = "metering_locations"
    melo_key: Mapped[str] = _key()
    melo_id: Mapped[str | None] = mapped_column(String(50), index=True)
    metering_operator_code: Mapped[str | None] = _s(20)


class LocationAssignment(MasterRecord, ValidityMixin, Base):
    """MaLo <-> MeLo, many-to-many over time. No 1:1 assumption."""

    __tablename__ = "location_assignments"
    assignment_key: Mapped[str] = _key()
    malo_key: Mapped[str | None] = _ref()
    melo_key: Mapped[str | None] = _ref()


class PodAssignment(MasterRecord, ValidityMixin, Base):
    """SAP Point of Delivery <-> market object. Explicit, because they are different concepts."""

    __tablename__ = "pod_assignments"
    assignment_key: Mapped[str] = _key()
    pod_key: Mapped[str | None] = _ref()
    market_object_type: Mapped[str | None] = _s(20)
    market_object_key: Mapped[str | None] = _ref()


ENTITY_MODELS: dict[EntityType, type[Any]] = {
    EntityType(m.__tablename__): m
    for m in (
        BusinessPartner,
        ContractAccount,
        ConnectionObject,
        Premise,
        Installation,
        Contract,
        DeviceLocation,
        Device,
        PointOfDelivery,
        MarketLocation,
        MeteringLocation,
        LocationAssignment,
        PodAssignment,
    )
}
