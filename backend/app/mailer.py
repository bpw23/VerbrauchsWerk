import os
import smtplib
from email.message import EmailMessage


def _setting(settings, name: str):
    if settings is None:
        return None
    if isinstance(settings, dict):
        return settings.get(name)
    return getattr(settings, name, None)


def _setting_or_env(settings, name: str, env_name: str, default=None):
    value = _setting(settings, name)
    if value is None:
        return os.getenv(env_name, default)
    return value


def _as_bool(value, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def smtp_settings_payload(settings=None) -> dict:
    port = int(_setting_or_env(settings, "smtp_port", "SMTP_PORT", 25) or 25)
    tls_default = port == 587
    ssl_default = port == 465
    return {
        "smtp_host": str(_setting_or_env(settings, "smtp_host", "SMTP_HOST", "") or ""),
        "smtp_port": port,
        "smtp_username": str(_setting_or_env(settings, "smtp_username", "SMTP_USERNAME", "") or ""),
        "smtp_use_tls": _as_bool(
            _setting_or_env(settings, "smtp_use_tls", "SMTP_USE_TLS", tls_default),
            tls_default,
        ),
        "smtp_use_ssl": _as_bool(
            _setting_or_env(settings, "smtp_use_ssl", "SMTP_USE_SSL", ssl_default),
            ssl_default,
        ),
        "smtp_from": str(_setting_or_env(settings, "smtp_from", "SMTP_FROM", "") or ""),
    }


def smtp_configured(settings=None) -> bool:
    return bool(smtp_settings_payload(settings)["smtp_host"].strip())


def send_email(
    recipient: str,
    subject: str,
    body: str,
    *,
    from_email: str | None = None,
    attachments: tuple[tuple[str, bytes, str], ...] = (),
    config=None,
) -> None:
    settings = smtp_settings_payload(config)
    host = settings["smtp_host"].strip()
    if not host:
        raise RuntimeError("SMTP_HOST ist nicht konfiguriert")
    if not recipient:
        raise ValueError("Eine E-Mail-Empfängeradresse ist erforderlich")

    port = settings["smtp_port"]
    username = settings["smtp_username"].strip()
    # Das Passwort bleibt bewusst ausschließlich in der Server-Umgebung.
    password = os.getenv("SMTP_PASSWORD", "")
    use_ssl = settings["smtp_use_ssl"]
    use_tls = settings["smtp_use_tls"]
    sender = (
        settings["smtp_from"].strip()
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
