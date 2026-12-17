import os
import smtplib
import ssl
from email.message import EmailMessage
from uuid import uuid4

from config import PUBLIC_URL, ROOT
from storage import write_atomic


def send_invite(email, group_name, invitation_id, token):
    mode = os.getenv("EMAIL_MODE", "disabled")
    message = EmailMessage()
    message["To"] = email
    message["From"] = os.getenv("SMTP_FROM", "edgesync@localhost")
    message["Subject"] = "Your EdgeSync invitation"
    link = f"{PUBLIC_URL}/dashboard#invite={invitation_id}.{token}"
    message.set_content(
        f'You were invited to join "{group_name}" on EdgeSync.\n\n'
        f"Open this link, then sign in or create an account with {email}:\n{link}\n\n"
        "This invitation expires in seven days."
    )
    if mode == "outbox":
        write_atomic(ROOT / ".mail-outbox" / f"{uuid4().hex}.eml", message.as_bytes())
        return "outbox"
    if mode != "smtp":
        raise RuntimeError("Configure invitation email delivery")
    host = os.environ["SMTP_HOST"]
    context = ssl.create_default_context()
    use_ssl = os.getenv("SMTP_SSL", "0") == "1"
    port = int(os.getenv("SMTP_PORT", "465" if use_ssl else "587"))
    connection = (smtplib.SMTP_SSL(host, port, timeout=10, context=context) if use_ssl
                  else smtplib.SMTP(host, port, timeout=10))
    with connection:
        if not use_ssl:
            connection.starttls(context=context)
        username = os.getenv("SMTP_USERNAME")
        if username:
            connection.login(username, os.environ["SMTP_PASSWORD"])
        connection.send_message(message)
    return "sent"
