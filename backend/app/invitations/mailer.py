import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings


class InvitationConfigurationError(Exception):
    pass


class InvitationCredentialError(Exception):
    pass


@dataclass(frozen=True)
class DeliveryResult:
    outcome: str
    detail: str


def _fernet() -> Fernet:
    configured = settings.invitation_encryption_key
    if configured is None or not configured.get_secret_value().strip():
        raise InvitationConfigurationError("Invitation encryption key is not configured")
    try:
        return Fernet(configured.get_secret_value().strip().encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise InvitationConfigurationError("Invitation encryption key is invalid") from exc


def validate_invitation_configuration() -> None:
    _fernet()


def encrypt_temporary_password(password: str) -> str:
    return _fernet().encrypt(password.encode("utf-8")).decode("ascii")


def decrypt_temporary_password(ciphertext: str) -> str:
    try:
        return _fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise InvitationCredentialError("Saved invitation credential is unavailable") from exc


def send_invitation(email: str, student_name: str, temporary_password: str) -> DeliveryResult:
    if settings.email_mode == "preview" and settings.smtp_host.casefold() not in {
        "localhost", "127.0.0.1", "::1", "mailpit"
    }:
        raise InvitationConfigurationError("Preview email mode requires a local SMTP capture server")

    message = EmailMessage()
    message["Subject"] = f"{settings.app_name} student portal invitation"
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message.set_content(
        f"""Hello {student_name},

You have been invited to the {settings.app_name} student portal.

Login email: {email}
Temporary password: {temporary_password}
Student portal: {settings.student_portal_url}

Sign in with these credentials and change the temporary password before using the portal. """
        f"""
Do not share your password with anyone, including placement staff. If you did not expect this invitation, contact your college placement cell.
"""
    )

    context = ssl.create_default_context()
    try:
        if settings.smtp_tls_mode == "ssl":
            client = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port,
                                      timeout=settings.smtp_timeout_seconds, context=context)
        else:
            client = smtplib.SMTP(settings.smtp_host, settings.smtp_port,
                                  timeout=settings.smtp_timeout_seconds)
        with client:
            client.ehlo()
            if settings.smtp_tls_mode == "starttls":
                client.starttls(context=context)
                client.ehlo()
            if settings.smtp_username:
                password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
                client.login(settings.smtp_username, password)
            refused = client.send_message(message)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
    except smtplib.SMTPAuthenticationError as exc:
        raise RuntimeError("smtp_auth_failed") from exc
    except smtplib.SMTPRecipientsRefused as exc:
        raise RuntimeError("smtp_recipient_rejected") from exc
    except smtplib.SMTPResponseException as exc:
        code = "smtp_rejected" if exc.smtp_code >= 500 else "smtp_temporary_failure"
        raise RuntimeError(code) from exc
    except (smtplib.SMTPException, OSError, TimeoutError) as exc:
        raise RuntimeError("smtp_connection_failed") from exc
    if settings.email_mode == "preview":
        return DeliveryResult(outcome="previewed", detail="Message accepted by local Mailpit preview; it was not delivered externally.")
    return DeliveryResult(outcome="sent", detail="Email accepted by the configured SMTP server.")
