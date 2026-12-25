"""HTTP behaviour that needs no database: probes, request ids and the error envelope.

The app's lifespan creates the engine and Redis client, but neither connects until
used, so these tests run without Postgres or Redis.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
from fastapi import FastAPI

from app.core.config import Settings
from app.main import create_app


@pytest.fixture
async def client(settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    app: FastAPI = create_app(settings)

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("kaboom")

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            yield c


async def test_liveness(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_request_id_generated_and_echoed(client: httpx.AsyncClient) -> None:
    generated = await client.get("/api/v1/health/live")
    assert len(generated.headers["X-Request-ID"]) == 32

    echoed = await client.get("/api/v1/health/live", headers={"X-Request-ID": "trace-123"})
    assert echoed.headers["X-Request-ID"] == "trace-123"


async def test_unsafe_request_id_replaced(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/live", headers={"X-Request-ID": "bad id\x7f"})
    assert response.headers["X-Request-ID"] != "bad id\x7f"


async def test_unknown_route_uses_error_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/nope", headers={"X-Request-ID": "rid-1"})
    assert response.status_code == 404
    assert response.json() == {
        "error": {
            "code": "not_found",
            "message": "Not Found",
            "details": None,
            "request_id": "rid-1",
        }
    }


async def test_validation_error_envelope(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "not-an-email", "password": "short", "full_name": ""},
    )
    assert response.status_code == 422
    body = response.json()["error"]
    assert body["code"] == "validation_error"
    failed_fields = {tuple(item["loc"])[-1] for item in body["details"]}
    assert failed_fields == {"email", "password", "full_name"}


async def test_password_needs_letter_and_digit(client: httpx.AsyncClient) -> None:
    response = await client.post(
        "/api/v1/auth/register",
        json={"email": "a@example.com", "password": "onlyletters", "full_name": "A"},
    )
    assert response.status_code == 422
    assert "letter and one digit" in response.json()["error"]["details"][0]["msg"]


async def test_me_without_credentials_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert response.json()["error"]["code"] == "not_authenticated"


async def test_malformed_bearer_token_is_401(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert response.status_code == 401


async def test_refresh_without_csrf_is_403(client: httpx.AsyncClient) -> None:
    response = await client.post("/api/v1/auth/refresh")
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_unhandled_exception_is_500_envelope(client: httpx.AsyncClient) -> None:
    response = await client.get("/boom", headers={"X-Request-ID": "rid-500"})
    assert response.status_code == 500
    assert response.headers["X-Request-ID"] == "rid-500"
    assert response.json()["error"] == {
        "code": "internal_error",
        "message": "An unexpected error occurred.",
        "details": None,
        "request_id": "rid-500",
    }


async def test_openapi_lists_auth_routes(client: httpx.AsyncClient) -> None:
    paths = (await client.get("/api/v1/openapi.json")).json()["paths"]
    for path in ("/api/v1/auth/login", "/api/v1/auth/refresh", "/api/v1/auth/me"):
        assert path in paths


async def test_preload_models_loads_each_model_and_survives_failures() -> None:
    from app.main import preload_models

    loaded: list[str] = []

    class Model:
        def __init__(self, name: str, *, fail: bool = False) -> None:
            self.name, self.fail = name, fail

        async def warm_up(self) -> None:
            if self.fail:
                raise RuntimeError("download failed")
            loaded.append(self.name)

    await preload_models(Model("embedder"), None, object(), Model("bad", fail=True), Model("rr"))
    assert loaded == ["embedder", "rr"]
