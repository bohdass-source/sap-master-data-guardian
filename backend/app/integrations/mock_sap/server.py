"""Mock source system: serves the fictional corrupted data set at paths that are not SAP paths.

uv run uvicorn app.integrations.mock_sap.server:app --port 8020
"""

import secrets
from functools import lru_cache
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import Settings, get_settings
from app.demo.generator import generate_corrupted
from app.domain.enums import EntityType
from app.integrations.mock_sap import SERVICE_NAME

MAX_PAGE_SIZE = 500


class MockPage(BaseModel):
    entity_type: EntityType
    page: int
    page_size: int
    total: int
    has_more: bool
    items: list[dict[str, Any]]


@lru_cache(maxsize=1)
def _records() -> dict[EntityType, list[dict[str, Any]]]:
    return generate_corrupted()[0]


_bearer = HTTPBearer(auto_error=False)


def _check_token(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    expected = settings.mock_sap_token.get_secret_value().encode()
    if credentials is None or not secrets.compare_digest(credentials.credentials.encode(), expected):
        raise HTTPException(401, "invalid token", headers={"WWW-Authenticate": "Bearer"})


def create_mock_app() -> FastAPI:
    app = FastAPI(
        title="Mock source system (fictional data)",
        description="Test double of SAP Master Data Guardian. Not an SAP interface.",
        version="1.0.0",
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": SERVICE_NAME}

    @app.get("/mock/master-data", dependencies=[Depends(_check_token)])
    def entities() -> dict[str, list[str]]:
        return {"entities": [et.value for et in EntityType]}

    @app.get("/mock/master-data/{entity}", dependencies=[Depends(_check_token)])
    def records(
        entity: EntityType,
        page: Annotated[int, Query(ge=1, le=100_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 200,
    ) -> MockPage:
        rows = _records()[entity]
        start = (page - 1) * page_size
        return MockPage(
            entity_type=entity,
            page=page,
            page_size=page_size,
            total=len(rows),
            has_more=start + page_size < len(rows),
            items=rows[start : start + page_size],
        )

    return app


app = create_mock_app()
