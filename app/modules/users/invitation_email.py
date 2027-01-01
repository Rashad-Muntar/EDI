from email.message import EmailMessage
from html import escape
from smtplib import SMTP, SMTP_SSL
from ssl import create_default_context
from urllib.parse import urlencode

from app.core.config import Settings


def send_invitation_email(
    settings: Settings, *, email: str, organization: str, org_id: str, role: str, token: str
) -> None:
    username = settings.invitation_smtp_username
    password = settings.invitation_smtp_password
    implicit_tls = settings.invitation_smtp_port == 465
    starttls = settings.invitation_smtp_starttls
    if implicit_tls and starttls:
        raise OSError("Invitation SMTP cannot use STARTTLS on the implicit TLS port.")
    if (username or password) and not (username and password and (implicit_tls or starttls)):
        raise OSError("Authenticated invitation SMTP requires credentials and TLS.")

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
    server = (settings.invitation_smtp_host, settings.invitation_smtp_port)
    if implicit_tls:
        connection = SMTP_SSL(*server, timeout=5, context=create_default_context())
    else:
        connection = SMTP(*server, timeout=5)
    with connection as smtp:
        if starttls:
            smtp.starttls(context=create_default_context())
        if username and password:
            smtp.login(username, password.get_secret_value())
        smtp.send_message(message)
