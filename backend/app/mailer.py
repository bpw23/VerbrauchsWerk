import os
import smtplib
from email.message import EmailMessage


def _env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def smtp_configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip())


def send_email(
    recipient: str,
    subject: str,
    body: str,
    *,
    from_email: str | None = None,
    attachments: tuple[tuple[str, bytes, str], ...] = (),
) -> None:
    host = os.getenv("SMTP_HOST", "").strip()
    if not host:
        raise RuntimeError("SMTP_HOST ist nicht konfiguriert")
    if not recipient:
        raise ValueError("Eine E-Mail-Empfängeradresse ist erforderlich")

    port = int(os.getenv("SMTP_PORT", "25"))
    username = os.getenv("SMTP_USERNAME", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = _env_bool("SMTP_USE_SSL", port == 465)
    use_tls = _env_bool("SMTP_USE_TLS", port == 587)
    sender = (
        os.getenv("SMTP_FROM", "").strip()
        or from_email
        or username
        or "VerbrauchsWerk <no-reply@localhost>"
    )

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    for filename, content, mime_type in attachments:
        maintype, subtype = mime_type.split("/", 1)
        message.add_attachment(content, maintype=maintype, subtype=subtype, filename=filename)

    smtp_class = smtplib.SMTP_SSL if use_ssl else smtplib.SMTP
    with smtp_class(host, port, timeout=int(os.getenv("SMTP_TIMEOUT", "15"))) as smtp:
        if use_tls and not use_ssl:
            smtp.starttls()
        if username:
            smtp.login(username, password)
        smtp.send_message(message)
