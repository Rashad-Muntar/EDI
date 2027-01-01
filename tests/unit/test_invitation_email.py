from unittest.mock import patch

import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.modules.users.invitation_email import send_invitation_email


@pytest.mark.parametrize(
    ("port", "starttls", "transport", "calls"),
    [
        (587, False, "SMTP", []),
        (587, True, "SMTP", ["starttls", "login", "send_message"]),
        (465, False, "SMTP_SSL", ["login", "send_message"]),
        (465, True, "SMTP_SSL", []),
    ],
)
def test_authenticated_invitation_smtp_requires_tls(
    port: int, starttls: bool, transport: str, calls: list[str]
) -> None:
    settings = Settings(
        _env_file=None,
        invitation_smtp_host="smtp.gmail.com",
        invitation_smtp_port=port,
        invitation_smtp_starttls=starttls,
        invitation_smtp_username="sender@example.com",
        invitation_smtp_password=SecretStr("test-app-password"),
        invitation_email_from="sender@example.com",
    )
    with patch(f"app.modules.users.invitation_email.{transport}") as smtp:
        invitation = dict(
            email="recipient@example.com", organization="Example",
            org_id="example", role="employee", token="example-token",
        )
        if not calls:
            with pytest.raises(OSError, match="TLS"):
                send_invitation_email(settings, **invitation)
            smtp.assert_not_called()
            return

        send_invitation_email(settings, **invitation)
        assert smtp.call_args.args == ("smtp.gmail.com", port)
        connection = smtp.return_value.__enter__.return_value
        assert [call[0] for call in connection.method_calls] == calls
        connection.login.assert_called_once_with("sender@example.com", "test-app-password")
        message = connection.send_message.call_args.args[0]
        assert message["To"] == "recipient@example.com"
        body = message.get_body(preferencelist=("plain",)).get_content()
        assert "#invitation/accept?" in body
        assert "#invitation/reject?" in body
