"""Gmail SMTP over verified TLS. Never print the message or credentials."""

from email.message import EmailMessage
from html import escape
import logging
import os
import smtplib
import ssl
from typing import Callable

from fastapi import HTTPException

from app.security import email_verification_required

Sender = Callable[[str, str, str | None], None]
log = logging.getLogger(__name__)


def message(sender: str, recipient: str, purpose: str, code: str | None):
    title = {
        "signup": "Verify your email",
        "reset": "Reset your password",
        "changed": "Your password was changed",
    }[purpose]
    body = (
        "Use this code within five minutes. Never share it with anyone."
        if code
        else "Your IRL password changed and existing sessions have ended."
    )
    if purpose == "signup":
        body = (
            "Enter this code on the Verify your email screen within five minutes. "
            "If you closed it, open IRL and select Enter verification code on the sign-in page. "
            "Never share this code."
        )
    note = (
        "If you did not request this code, you can ignore this email."
        if code
        else "If this was not you, reset your password from the IRL sign-in page."
    )
    msg = EmailMessage()
    msg["From"] = f"IRL <{sender}>"
    msg["To"] = recipient
    msg["Subject"] = f"IRL | {title}"
    msg.set_content(f"{title}\n\n{code or ''}\n{body}\n\n{note}")
    digits = (
        f'<p style="font-size:32px;letter-spacing:8px;color:#373080"><b>{escape(code)}</b></p>'
        if code
        else ""
    )
    msg.add_alternative(
        f"""
        <div style="max-width:480px;margin:auto;padding:28px;font:16px Arial;color:#19182c">
          <strong style="color:#373080;font-size:24px">IRL</strong>
          <h1 style="font-size:24px">{title}</h1>{digits}<p>{body}</p>
          <p style="color:#646275">{note}</p>
        </div>""",
        subtype="html",
    )
    return msg


def get_sender() -> Sender | None:
    if not email_verification_required():
        return None
    address = os.getenv("GMAIL_ADDRESS", "").strip()
    password = os.getenv("GMAIL_APP_PASSWORD", "").replace(" ", "")
    if not address or not password:
        raise HTTPException(503, "Email delivery is not configured.")

    def send(recipient, purpose, code):
        msg = message(address, recipient, purpose, code)
        with smtplib.SMTP_SSL(
            "smtp.gmail.com", 465, timeout=8, context=ssl.create_default_context()
        ) as smtp:
            smtp.login(address, password)
            smtp.send_message(msg)

    return send


def deliver(
    sender: Sender, address: str, purpose: str, code: str | None = None
) -> bool:
    try:
        sender(address, purpose, code)
        return True
    except (OSError, ValueError, smtplib.SMTPException):
        log.error("IRL email delivery failed for %s", purpose)
        return False
