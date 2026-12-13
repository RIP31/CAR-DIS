"""Transactional email.

* ``outbox`` - development/test only: messages are kept in memory and a log
  line records that an email was queued (never its link or token).
* ``resend`` - production: https://resend.com HTTP API (serverless friendly).
"""

from __future__ import annotations

import html
import logging
import threading
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core.settings import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str


class EmailSender(Protocol):
    def send(self, message: EmailMessage) -> None: ...


class EmailDeliveryError(RuntimeError):
    pass


class OutboxEmailSender:
    def __init__(self) -> None:
        self.messages: list[EmailMessage] = []
        self._lock = threading.Lock()

    def send(self, message: EmailMessage) -> None:
        with self._lock:
            self.messages.append(message)
            if len(self.messages) > 100:
                self.messages.pop(0)
        logger.info("email_queued_in_outbox", extra={"subject": message.subject})


class ResendEmailSender:
    API_URL = "https://api.resend.com/emails"

    def __init__(self, api_key: str, sender: str) -> None:
        self._api_key = api_key
        self._sender = sender

    def send(self, message: EmailMessage) -> None:
        try:
            response = httpx.post(
                self.API_URL,
                headers={"Authorization": f"Bearer {self._api_key}"},
                json={
                    "from": self._sender,
                    "to": [message.to],
                    "subject": message.subject,
                    "text": message.text,
                    "html": message.html,
                },
                timeout=10,
            )
        except httpx.HTTPError as exc:
            raise EmailDeliveryError("Email provider unreachable") from exc
        if response.status_code >= 400:
            raise EmailDeliveryError(f"Email provider returned {response.status_code}")


_sender: EmailSender | None = None


def get_email_sender() -> EmailSender:
    global _sender
    if _sender is None:
        settings = get_settings()
        if settings.email_provider == "resend":
            _sender = ResendEmailSender(settings.resend_api_key, settings.email_from)
        else:
            _sender = OutboxEmailSender()
    return _sender


def set_email_sender(sender: EmailSender | None) -> None:
    global _sender
    _sender = sender


def _render(title: str, intro: str, link: str, action: str, footer: str) -> tuple[str, str]:
    text = f"{title}\n\n{intro}\n\n{action}: {link}\n\n{footer}\n"
    safe_link = html.escape(link, quote=True)
    body = (
        f"<h2>{html.escape(title)}</h2><p>{html.escape(intro)}</p>"
        f'<p><a href="{safe_link}">{html.escape(action)}</a></p>'
        f"<p style=\"color:#64748b;font-size:12px\">{html.escape(footer)}</p>"
    )
    return text, body


def password_reset_email(to: str, link: str, minutes: int) -> EmailMessage:
    text, body = _render(
        "Reset your CAR-DIS password",
        "We received a request to reset your password.",
        link,
        "Choose a new password",
        f"This link expires in {minutes} minutes and can be used once. If you did not ask for it, ignore this email.",
    )
    return EmailMessage(to=to, subject="Reset your CAR-DIS password", text=text, html=body)


def verification_email(to: str, link: str, hours: int) -> EmailMessage:
    text, body = _render(
        "Confirm your email address",
        "Please confirm your email address to finish setting up your CAR-DIS account.",
        link,
        "Verify email",
        f"This link expires in {hours} hours.",
    )
    return EmailMessage(to=to, subject="Confirm your CAR-DIS email address", text=text, html=body)
