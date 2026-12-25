"""End-to-end auth flows against a real database."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi import FastAPI
from sqlalchemy import func, select, update

from app.api.cookies import ACCESS_COOKIE, CSRF_COOKIE, CSRF_HEADER, REFRESH_COOKIE
from app.api.deps import CurrentUser
from app.db.models import RefreshToken, User, Workspace, WorkspaceMember, WorkspaceRole
from app.tests.integration.conftest import RecordingEmailSender, make_client

EMAIL = "ada@example.com"
PASSWORD = "analytical-engine-1843"


async def register(client: httpx.AsyncClient, email: str = EMAIL) -> httpx.Response:
    return await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": PASSWORD, "full_name": "Ada Lovelace"},
    )


async def login(client: httpx.AsyncClient, password: str = PASSWORD) -> httpx.Response:
    return await client.post("/api/v1/auth/login", json={"email": EMAIL, "password": password})


def session_cookies(response: httpx.Response) -> dict[str, str]:
    return {name: response.cookies[name] for name in (REFRESH_COOKIE, CSRF_COOKIE)}


async def refresh_with(app: FastAPI, cookies: dict[str, str]) -> httpx.Response:
    async with make_client(app, cookies) as c:
        return await c.post("/api/v1/auth/refresh", headers={CSRF_HEADER: cookies[CSRF_COOKIE]})


async def test_register_creates_user_and_personal_workspace(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    response = await register(client, email="  Ada@Example.COM ")
    assert response.status_code == 201
    body = response.json()
    assert body["email"] == EMAIL
    assert "password_hash" not in body

    async with app.state.db.session() as session:
        role = await session.scalar(
            select(WorkspaceMember.role)
            .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
            .where(WorkspaceMember.user_id == body["id"], Workspace.owner_id == body["id"])
        )
    assert role == WorkspaceRole.OWNER


async def test_duplicate_email_is_conflict(client: httpx.AsyncClient) -> None:
    assert (await register(client)).status_code == 201
    duplicate = await register(client, email="ADA@example.com")
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "conflict"


async def test_login_sets_cookies_and_both_auth_modes_work(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    response = await login(client)
    assert response.status_code == 200
    access_token = response.json()["access_token"]

    set_cookies = {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}
    assert "HttpOnly" in set_cookies[ACCESS_COOKIE]
    assert "HttpOnly" in set_cookies[REFRESH_COOKIE]
    assert "Path=/api/v1/auth" in set_cookies[REFRESH_COOKIE]
    assert "HttpOnly" not in set_cookies[CSRF_COOKIE]

    by_cookie = await client.get("/api/v1/auth/me")
    assert by_cookie.status_code == 200
    assert by_cookie.json()["email"] == EMAIL

    async with make_client(app) as anonymous:
        by_bearer = await anonymous.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"}
        )
    assert by_bearer.status_code == 200


async def test_bad_password_and_unknown_email_look_identical(client: httpx.AsyncClient) -> None:
    await register(client)
    wrong_password = await login(client, password="wrong-password-1")
    unknown = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert wrong_password.status_code == unknown.status_code == 401
    assert wrong_password.json()["error"]["message"] == unknown.json()["error"]["message"]


async def test_inactive_user_cannot_log_in(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    async with app.state.db.session() as session:
        await session.execute(update(User).values(is_active=False))
        await session.commit()
    assert (await login(client)).status_code == 401


async def test_refresh_rotates_and_reuse_revokes_the_family(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    original = session_cookies(await login(client))

    rotated_response = await refresh_with(app, original)
    assert rotated_response.status_code == 200
    rotated = session_cookies(rotated_response)
    assert rotated[REFRESH_COOKIE] != original[REFRESH_COOKIE]

    # Replaying the already-rotated token = theft. It fails...
    replay = await refresh_with(app, original)
    assert replay.status_code == 401
    # ...and takes the legitimate, newer token down with it.
    assert (await refresh_with(app, rotated)).status_code == 401

    async with app.state.db.session() as session:
        live = await session.scalar(
            select(func.count()).select_from(RefreshToken).where(RefreshToken.revoked_at.is_(None))
        )
    assert live == 0


async def test_refresh_requires_matching_csrf_header(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    cookies = session_cookies(await login(client))
    async with make_client(app, cookies) as c:
        response = await c.post("/api/v1/auth/refresh", headers={CSRF_HEADER: "forged"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "csrf_failed"


async def test_cookie_auth_on_unsafe_method_requires_csrf(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    @app.post("/api/v1/_test/whoami")
    async def whoami(user: CurrentUser) -> dict[str, str]:
        return {"email": user.email}

    await register(client)
    response = await login(client)
    csrf = response.cookies[CSRF_COOKIE]

    assert (await client.post("/api/v1/_test/whoami")).status_code == 403
    assert (
        await client.post("/api/v1/_test/whoami", headers={CSRF_HEADER: csrf})
    ).status_code == 200

    async with make_client(app) as bearer_client:
        bearer = await bearer_client.post(
            "/api/v1/_test/whoami",
            headers={"Authorization": f"Bearer {response.json()['access_token']}"},
        )
    assert bearer.status_code == 200


async def test_logout_revokes_refresh_and_clears_cookies(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    cookies = session_cookies(await login(client))

    response = await client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    cleared = " ".join(response.headers.get_list("set-cookie"))
    assert f'{REFRESH_COOKIE}=""' in cleared or f"{REFRESH_COOKIE}=;" in cleared

    assert (await refresh_with(app, cookies)).status_code == 401


async def test_password_reset_flow(
    app: FastAPI, client: httpx.AsyncClient, outbox: RecordingEmailSender
) -> None:
    await register(client)
    session = session_cookies(await login(client))

    requested = await client.post("/api/v1/auth/password-reset/request", json={"email": EMAIL})
    assert requested.status_code == 202
    assert len(outbox.password_resets) == 1
    to, url = outbox.password_resets[0]
    assert to == EMAIL
    token = parse_qs(urlsplit(url).query)["token"][0]

    new_password = "difference-engine-1822"
    confirmed = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": new_password},
    )
    assert confirmed.status_code == 200

    assert (await login(client)).status_code == 401
    assert (await login(client, password=new_password)).status_code == 200
    # Existing sessions were signed out.
    assert (await refresh_with(app, session)).status_code == 401

    reused = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": token, "new_password": "another-password-9"},
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_token"


async def test_password_reset_for_unknown_email_is_silent(
    client: httpx.AsyncClient, outbox: RecordingEmailSender
) -> None:
    response = await client.post(
        "/api/v1/auth/password-reset/request", json={"email": "ghost@example.com"}
    )
    assert response.status_code == 202
    assert outbox.password_resets == []


async def test_newer_reset_link_invalidates_older_one(
    client: httpx.AsyncClient, outbox: RecordingEmailSender
) -> None:
    await register(client)
    for _ in range(2):
        await client.post("/api/v1/auth/password-reset/request", json={"email": EMAIL})
    old_token = parse_qs(urlsplit(outbox.password_resets[0][1]).query)["token"][0]

    response = await client.post(
        "/api/v1/auth/password-reset/confirm",
        json={"token": old_token, "new_password": "brand-new-pass-1"},
    )
    assert response.status_code == 400


async def test_readiness_reports_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    assert response.json()["checks"]["database"] == "ok"
