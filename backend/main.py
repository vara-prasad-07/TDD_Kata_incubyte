from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.admin_events import router as admin_events_router
from app.api.auth import router as auth_router
from app.api.bookings import router as bookings_router
from app.api.events import router as events_router

app = FastAPI(title="kata_backend")
app.include_router(auth_router)
app.include_router(bookings_router)
app.include_router(events_router)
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
