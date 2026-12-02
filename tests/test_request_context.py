import json
import logging
import uuid

import pytest
import respx
from httpx import ASGITransport, AsyncClient, Response

from app.main import app
from app.core.config import settings
from app.core.database import Base, engine, SessionLocal
from app.core.logs import JsonFormatter
from app.core.models import Client, ApiKey
from app.core.security import generate_api_key, hash_api_key


class _JsonLines(logging.Handler):
    # formats at emit time, while the request ID context is still set
    def __init__(self):
        super().__init__()
        self.setFormatter(JsonFormatter())
        self.lines = []

    def emit(self, record):
        self.lines.append(json.loads(self.format(record)))


@pytest.fixture
def access_lines():
    handler = _JsonLines()
    logger = logging.getLogger("forge.access")
    logger.addHandler(handler)
    yield handler.lines
    logger.removeHandler(handler)


@pytest.fixture
def db_tables():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


def _create_test_client_with_key() -> tuple[str, str]:
    db = SessionLocal()
    client = Client(name="Test Client", tier="free")
    db.add(client)
    db.flush()
    raw_key = generate_api_key()
    db.add(ApiKey(client_id=client.id, key_hash=hash_api_key(raw_key)))
    db.commit()
    client_id = str(client.id)
    db.close()
    return raw_key, client_id


async def _get(path: str, headers: dict | None = None):
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers=headers)


@pytest.mark.asyncio
async def test_request_id_is_generated_when_missing():
    resp = await _get("/health")

    # raises if the header is missing or not a UUID
    uuid.UUID(resp.headers["x-request-id"])


@pytest.mark.asyncio
async def test_valid_incoming_request_id_is_echoed():
    incoming = str(uuid.uuid4())

    resp = await _get("/health", headers={"X-Request-ID": incoming})

    assert resp.headers["x-request-id"] == incoming


@pytest.mark.asyncio
async def test_invalid_incoming_request_id_is_replaced():
    resp = await _get("/health", headers={"X-Request-ID": "not-a-uuid; drop table"})

    returned = resp.headers["x-request-id"]
    assert returned != "not-a-uuid; drop table"
    uuid.UUID(returned)


@pytest.mark.asyncio
async def test_access_log_line_has_request_fields(access_lines):
    resp = await _get("/health")

    assert len(access_lines) == 1
    line = access_lines[0]
    assert line["msg"] == "request"
    assert line["method"] == "GET"
    assert line["route"] == "/health"
    assert line["status"] == 200
    assert line["request_id"] == resp.headers["x-request-id"]
    assert "duration_ms" in line
    assert line["client_id"] is None


@pytest.mark.asyncio
async def test_metrics_scrapes_are_not_logged(access_lines):
    await _get("/metrics")

    assert access_lines == []


@pytest.mark.asyncio
@respx.mock
async def test_access_log_includes_client_id_after_auth(access_lines, db_tables):
    raw_key, client_id = _create_test_client_with_key()
    respx.post(f"{settings.inference_base_url}/v1/chat/completions").mock(
        return_value=Response(200, json={
            "choices": [{"message": {"role": "assistant", "content": "hi"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        })
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        await client.post(
            "/v1/chat/completions",
            headers={"Authorization": f"Bearer {raw_key}"},
            json={"model": "llama3.2:1b", "messages": [{"role": "user", "content": "hi"}]},
        )

    assert access_lines[-1]["client_id"] == client_id
    assert access_lines[-1]["route"] == "/v1/chat/completions"
