"""The field catalogue and the database tables must describe the same columns."""

import pytest
from app.domain.catalog import CATALOG, FieldType, pii_fields
from app.domain.enums import EntityType
from app.models import ENTITY_MODELS
from sqlalchemy import Date, Integer, String

TECHNICAL_COLUMNS = {"id", "snapshot_id", "source_record_id"}


def test_every_entity_type_has_a_definition_and_a_table() -> None:
    assert set(CATALOG) == set(EntityType) == set(ENTITY_MODELS)


@pytest.mark.parametrize("entity_type", list(EntityType))
def test_columns_match_the_catalogue(entity_type: EntityType) -> None:
    definition = CATALOG[entity_type]
    table = ENTITY_MODELS[entity_type].__table__
    assert set(table.columns.keys()) - TECHNICAL_COLUMNS == set(definition.field_names)
    for field in definition.fields:
        column = table.columns[field.name]
        assert column.nullable is (field.name != definition.key)
        if field.type is FieldType.DATE:
            assert isinstance(column.type, Date)
        elif field.type is FieldType.INTEGER:
            assert isinstance(column.type, Integer)
        else:
            assert isinstance(column.type, String)
            assert column.type.length == field.max_length, field.name


@pytest.mark.parametrize("entity_type", list(EntityType))
def test_definition_is_consistent(entity_type: EntityType) -> None:
    definition = CATALOG[entity_type]
    assert len(set(definition.field_names)) == len(definition.fields)
    assert definition.key in definition.field_names
    assert definition.key not in pii_fields(entity_type)
    for field in definition.fields:
        assert (field.type is FieldType.ENUM) == bool(field.enum_values)
        assert all(len(v) <= field.max_length for v in field.enum_values)
        if field.ref is not None:
            assert field.max_length == CATALOG[field.ref].field(CATALOG[field.ref].key).max_length
