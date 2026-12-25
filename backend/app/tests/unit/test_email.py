"""Outgoing email: message building, SMTP delivery and choosing the transport."""

from __future__ import annotations

import asyncio
import smtplib
from email.message import EmailMessage
from typing import Any

import pytest

from app.services import email as email_module
from app.services.email import LoggingEmailSender, SmtpEmailSender, build_email_sender
from app.tests.conftest import make_settings

INVITE = {
    "to": "new@example.com",
    "workspace_name": "Team\r\nBcc: victim@example.com <b>",
    "inviter_name": "Ada",
    "invite_url": "http://localhost:5173/invite?token=abc",
}


class FakeSMTP:
    """Records what a real server would receive."""

    calls: list[Any] = []
    fail_login = False

    def __init__(self, host: str, port: int, **_: Any) -> None:
        type(self).calls.append(("connect", host, port))

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def starttls(self, **_: Any) -> None:
        type(self).calls.append(("starttls",))

    def login(self, username: str, password: str) -> None:
        if type(self).fail_login:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        type(self).calls.append(("login", username))

    def send_message(self, message: EmailMessage) -> None:
        type(self).calls.append(("send", message))


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch) -> type[FakeSMTP]:
    FakeSMTP.calls, FakeSMTP.fail_login = [], False
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)
    return FakeSMTP


def sender(port: int = 587) -> SmtpEmailSender:
    built = build_email_sender(
        make_settings(
            smtp_host="smtp.example.com",
            smtp_port=port,
            smtp_username="app@example.com",
            smtp_password="test-only",
        )
    )
    assert isinstance(built, SmtpEmailSender)
    return built


async def test_invitation_is_sent_over_tls(smtp: type[FakeSMTP]) -> None:
    assert await sender().send_invitation(**INVITE) is True
    assert [c[0] for c in smtp.calls] == ["connect", "starttls", "login", "send"]
    message: EmailMessage = smtp.calls[-1][1]
    assert message["To"] == "new@example.com" and "app@example.com" in message["From"]
    assert message["Bcc"] is None  # a workspace name cannot add headers
    plain, rich = (part.get_content() for part in message.iter_parts())
    assert INVITE["invite_url"] in plain and INVITE["invite_url"] in rich
    assert "<b>" not in rich  # user text is escaped


async def test_port_465_uses_tls_from_the_start(smtp: type[FakeSMTP]) -> None:
    assert await sender(465).send_invitation(**INVITE) is True
    assert [c[0] for c in smtp.calls] == ["connect", "login", "send"]


async def test_failed_delivery_is_reported_not_raised(smtp: type[FakeSMTP]) -> None:
    smtp.fail_login = True
    assert await sender().send_invitation(**INVITE) is False


async def test_password_reset_is_sent_in_the_background(smtp: type[FakeSMTP]) -> None:
    await sender().send_password_reset(to="a@example.com", reset_url="http://x/reset?token=t")
    await asyncio.gather(*email_module._background)
    assert smtp.calls[-1][0] == "send"


async def test_half_filled_settings_fall_back_to_the_log() -> None:
    built = build_email_sender(make_settings(smtp_host="smtp.example.com", smtp_password=""))
    assert isinstance(built, LoggingEmailSender)
    assert await built.send_invitation(**INVITE) is False
