import pytest
from sqlalchemy.engine import make_url

from app.db.session import database_connection_options


@pytest.mark.parametrize(
    "host",
    ["db.example.supabase.co", "aws-0-region.pooler.supabase.com"],
)
def test_plain_supabase_connection_uses_asyncpg_and_tls(host):
    url, options = database_connection_options(
        f"postgresql://postgres:example%40only@{host}:5432/postgres"
    )

    assert url.drivername == "postgresql+asyncpg"
    assert url.password == "example@only"
    assert make_url(options["dsn"]).query == {"sslmode": "require"}


def test_supabase_explicit_certificate_options_are_preserved():
    _, options = database_connection_options(
        "postgresql://postgres:example@db.example.supabase.co:5432/postgres"
        "?sslmode=verify-full&sslrootcert=%2Fcerts%2Fsupabase.crt"
    )

    assert make_url(options["dsn"]).query == {
        "sslmode": "verify-full", "sslrootcert": "/certs/supabase.crt",
    }


@pytest.mark.parametrize(
    "value",
    ["postgresql+asyncpg://edi:dev@localhost:5432/edi", "sqlite+aiosqlite:///:memory:"],
)
def test_existing_explicit_driver_urls_are_preserved(value):
    assert database_connection_options(value) == (make_url(value), {})
