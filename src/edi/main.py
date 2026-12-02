from fastapi import FastAPI, HTTPException

from edi.infrastructure.database.health import (
    check_database_connection,
)

app = FastAPI(
    title="Enterprise Document Intelligence",
)

# from edi.core.config import settings

# print("Password loaded:", bool(settings.DB_PASSWORD))
# print("Password length:", len(settings.DB_PASSWORD))


@app.get("/health/database")
def database_health():
    if not check_database_connection():
        raise HTTPException(
            status_code=503,
            detail="Database connection failed",
        )

    return {
        "status": "healthy",
        "database": "connected",
    }