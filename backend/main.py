import os

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.admin_events import router as admin_events_router
from app.api.auth import router as auth_router
from app.api.bookings import router as bookings_router
from app.api.checkout import router as checkout_router
from app.api.events import router as events_router
from app.db import Base, get_db
from app.security import get_jwt_settings

app = FastAPI(title="kata_backend")
app.include_router(auth_router)
app.include_router(bookings_router)
app.include_router(events_router)
app.include_router(checkout_router)
app.include_router(admin_events_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, error: RequestValidationError):
    # FastAPI's default includes input values, potentially even the entire body.
    return JSONResponse(
        status_code=422,
        content={"detail": [
            {"loc": item["loc"], "msg": item["msg"], "type": item["type"]}
            for item in error.errors()
        ]},
    )


@app.get("/health")
def health_check():
    return {"status": "healthy"}


@app.get("/api/ready")
def readiness(response: Response, session: Session = Depends(get_db)):
    try:
        get_jwt_settings()
        # Resolve every mapped column without reading customer records.
        for table in Base.metadata.sorted_tables:
            session.execute(select(table).limit(0))
    except (SQLAlchemyError, ValueError):
        raise HTTPException(status_code=503, detail="Service unavailable") from None
    response.headers["Cache-Control"] = "no-store"
    return {"status": "ready", "release": os.getenv("IRL_RELEASE", "local")}
