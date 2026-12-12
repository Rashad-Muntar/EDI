from fastapi import FastAPI, HTTPException

from edi.infrastructure.database.health import (
    check_database_connection,
)
from edi.modules.organization.api.routes.organization_routes import (
    router as organization_router,
)

from edi.modules.knowledge.api.routes.question_routes import (
    router as question_router,
)

app = FastAPI(
    title="Enterprise Document Intelligence",
)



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

app.include_router(organization_router, prefix="/api/v1")
app.include_router(question_router, prefix="/api/v1")
