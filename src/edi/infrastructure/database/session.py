from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from collections.abc import Generator
from sqlalchemy.orm import Session
from sqlalchemy.ext.declarative import declarative_base
from edi.core.config import settings


engine = create_engine(
    settings.DATABASE_URL,
    # pool_pre_ping=True,
    # pool_size=5,
    # max_overflow=10,
    # pool_timeout=30,
    # pool_recycle=1800,
)
print("ENGINE VALUE:", engine)
from sqlalchemy.engine import make_url

# url = make_url(settings.DATABASE_URL)

# print("Database host:", url.host)
# print("Database port:", url.port)
# print("Database name:", url.database)
# print("Database username:", url.username)
SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
)



def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()

    try:
        yield db
    finally:
        db.close()