"""Outbound email: SMTP when it is configured, otherwise a logging stand-in."""

from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Protocol

import anyio

from app.core.config import Settings

logger = logging.getLogger(__name__)

APP_NAME = "TextraDoc AI"
_TIMEOUT_SECONDS = 20


class EmailSender(Protocol):
    """Anything that can deliver transactional email."""

    async def send_password_reset(self, *, to: str, reset_url: str) -> None:
        """Deliver a password reset link."""

    async def send_invitation(
        self, *, to: str, workspace_name: str, inviter_name: str, invite_url: str
    ) -> bool:
        """Deliver a workspace invitation link; False when it could not be sent."""

    async def send_added_to_workspace(
        self, *, to: str, workspace_name: str, inviter_name: str, workspace_url: str
    ) -> bool:
        """Tell someone who already has an account; False when it could not be sent."""


class LoggingEmailSender:
    """Writes emails to the log instead of sending them.

    Links are only logged outside production, since anyone who can read the logs
    could otherwise use them.
    """

    def __init__(self, *, reveal_links: bool) -> None:
        self._reveal_links = reveal_links

    def _log(self, kind: str, to: str, url: str) -> None:
        if self._reveal_links:
            logger.info("%s email not sent: SMTP is off", kind, extra={"to": to, "url": url})
        else:
            logger.warning("%s email not sent: SMTP is not configured", kind)

    async def send_password_reset(self, *, to: str, reset_url: str) -> None:
        """Log the reset email."""
        self._log("password reset", to, reset_url)

    async def send_invitation(
        self, *, to: str, workspace_name: str, inviter_name: str, invite_url: str
    ) -> bool:
        """Log the invitation email."""
        self._log("invitation", to, invite_url)
        return False

    async def send_added_to_workspace(
        self, *, to: str, workspace_name: str, inviter_name: str, workspace_url: str
    ) -> bool:
        """Log the notice."""
        self._log("added to workspace", to, workspace_url)
        return False


def _one_line(value: str) -> str:
    """Names come from users: no line breaks may reach a mail header."""
    return " ".join(value.split())


def build_message(
    *, sender: str, to: str, subject: str, lines: list[str], button: str, url: str
) -> EmailMessage:
    """A plain-text email with an HTML version. Every value is escaped in the HTML."""
    message = EmailMessage()
    message["Subject"] = _one_line(subject)
    message["From"] = formataddr((APP_NAME, sender))
    message["To"] = to
    message["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or "localhost")
    message.set_content("\n\n".join([lines[0], f"{button}: {url}", *lines[1:]]) + "\n")
    first, *rest = (f"<p>{html.escape(line)}</p>" for line in lines)
    link = html.escape(url, quote=True)
    message.add_alternative(
        '<div style="font-family:Arial,sans-serif;font-size:15px;line-height:1.5;color:#1f2937">'
        f"{first}"
        f'<p><a href="{link}" style="display:inline-block;padding:10px 18px;border-radius:6px;'
        f'background:#4f46e5;color:#ffffff;text-decoration:none">{html.escape(button)}</a></p>'
        f'<p style="font-size:13px;color:#6b7280">Or open this link:<br>{link}</p>'
        f"{''.join(rest)}</div>",
        subtype="html",
    )
    return message


class SmtpEmailSender:
    """Sends through an SMTP server (Gmail, Brevo, SES, ...), always over TLS.

    Port 465 uses TLS from the start; any other port must upgrade with STARTTLS before
    the password is sent.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
        invitation_ttl_days: int,
        reset_ttl_minutes: int,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender
        self._invitation_ttl_days = invitation_ttl_days
        self._reset_ttl_minutes = reset_ttl_minutes

    def _deliver(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        client: smtplib.SMTP
        if self._port == smtplib.SMTP_SSL_PORT:
            client = smtplib.SMTP_SSL(
                self._host, self._port, timeout=_TIMEOUT_SECONDS, context=context
            )
        else:
            client = smtplib.SMTP(self._host, self._port, timeout=_TIMEOUT_SECONDS)
        with client:
            if self._port != smtplib.SMTP_SSL_PORT:
                client.starttls(context=context)
            client.login(self._username, self._password)
            client.send_message(message)

    async def _send(self, kind: str, message: EmailMessage) -> bool:
        try:
            await anyio.to_thread.run_sync(self._deliver, message)
        except (OSError, smtplib.SMTPException) as exc:
            # The class and code say what went wrong; the text may repeat the address.
            code = getattr(exc, "smtp_code", None)
            logger.error("%s email failed: %s (code %s)", kind, type(exc).__name__, code)
            return False
        logger.info("%s email sent", kind)
        return True

    async def send_password_reset(self, *, to: str, reset_url: str) -> None:
        """Send the reset link in the background.

        Waiting for the mail server here would make the request slower for addresses
        that have an account, which would reveal who is registered.
        """
        message = build_message(
            sender=self._sender,
            to=to,
            subject=f"Reset your {APP_NAME} password",
            lines=[
                f"Someone asked to reset the password of your {APP_NAME} account.",
                f"The link works once and expires in {self._reset_ttl_minutes} minutes. "
                "If this was not you, ignore this email: your password stays the same.",
            ],
            button="Choose a new password",
            url=reset_url,
        )
        task = asyncio.create_task(self._send("password reset", message))
        _background.add(task)
        task.add_done_callback(_background.discard)

    async def send_invitation(
        self, *, to: str, workspace_name: str, inviter_name: str, invite_url: str
    ) -> bool:
        """Send the invitation link."""
        message = build_message(
            sender=self._sender,
            to=to,
            subject=f"{inviter_name} invited you to {workspace_name}",
            lines=[
                f'{inviter_name} invited you to the workspace "{workspace_name}" on {APP_NAME}.',
                f"Sign in or create an account with this email address ({to}). The link works "
                f"once and expires in {self._invitation_ttl_days} days.",
            ],
            button="Accept the invitation",
            url=invite_url,
        )
        return await self._send("invitation", message)

    async def send_added_to_workspace(
        self, *, to: str, workspace_name: str, inviter_name: str, workspace_url: str
    ) -> bool:
        """Tell an existing user about the new workspace."""
        message = build_message(
            sender=self._sender,
            to=to,
            subject=f"{inviter_name} added you to {workspace_name}",
            lines=[
                f'{inviter_name} added you to the workspace "{workspace_name}" on {APP_NAME}.',
                "Sign in with your existing account to open it.",
            ],
            button="Open the workspace",
            url=workspace_url,
        )
        return await self._send("added to workspace", message)


# Strong references: the event loop only keeps weak ones to running tasks.
_background: set[asyncio.Task[bool]] = set()


def build_email_sender(settings: Settings) -> EmailSender:
    """SMTP when it is fully configured, otherwise the logging stand-in."""
    host, username, password = settings.smtp_host, settings.smtp_username, settings.smtp_password
    if not settings.smtp_configured or not host or not username or not password:
        return LoggingEmailSender(reveal_links=not settings.is_production)
    return SmtpEmailSender(
        host=host,
        port=settings.smtp_port,
        username=username,
        password=password.get_secret_value(),
        sender=settings.smtp_from or username,
        invitation_ttl_days=settings.invitation_ttl_days,
        reset_ttl_minutes=settings.password_reset_ttl_minutes,
    )
