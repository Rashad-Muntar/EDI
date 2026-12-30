from email.message import EmailMessage
from html import escape
from smtplib import SMTP
from urllib.parse import urlencode

from app.core.config import Settings


def send_invitation_email(
    settings: Settings, *, email: str, organization: str, org_id: str, role: str, token: str
) -> None:
    base = str(settings.invitation_frontend_url).rstrip("/")
    params = urlencode({"org": org_id, "token": token})
    accept = f"{base}/#invitation/accept?{params}"
    reject = f"{base}/#invitation/reject?{params}"
    role_name = "Organization Admin" if role == "org_admin" else "Employee"
    intro = f"{organization} has invited you to join EDI as an {role_name}."
    expiry = "This invitation expires in seven days."
    message = EmailMessage()
    message["Subject"] = "You have been invited to join an organization in EDI"
    message["From"] = settings.invitation_email_from
    message["To"] = email
    message.set_content(f"{intro}\n\nAccept: {accept}\nReject: {reject}\n\n{expiry}\n")
    message.add_alternative(
        f'<p>{escape(intro)}</p><p>'
        f'<a style="display:inline-block;padding:10px 16px;background:#00644f;color:white;'
        f'text-decoration:none;border-radius:6px" href="{escape(accept)}">Accept invitation</a> '
        f'<a style="display:inline-block;padding:10px 16px;border:1px solid #912d2a;color:#912d2a;'
        f'text-decoration:none;border-radius:6px" href="{escape(reject)}">Reject invitation</a>'
        f'</p><p>{expiry}</p>',
        subtype="html",
    )
    with SMTP(settings.invitation_smtp_host, settings.invitation_smtp_port, timeout=5) as smtp:
        smtp.send_message(message)
