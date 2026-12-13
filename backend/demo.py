"""Local Docker demo only. Never seed credentials in the normal API entrypoint."""

import os
import secrets

import uvicorn
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect
from starlette.exceptions import HTTPException

from app.db import Base, SessionLocal, engine
from app.models import User
from app.services.auth import password_hasher
from main import app
from migrate import upgrade
from sample_events import seed


class Frontend(StaticFiles):
    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except HTTPException as error:
            # React Router handles page refreshes. Preserve API and asset errors.
            if error.status_code != 404 or path.split("/")[0] == "api" or "." in path:
                raise
            return await super().get_response("index.html", scope)


def initialize():
    if engine.url.database != "irl_demo":
        raise RuntimeError("The Docker demo requires its own irl_demo database.")
    fresh = not inspect(engine).has_table("users")
    if fresh:
        Base.metadata.create_all(engine)
    upgrade(engine)
    if fresh:
        with SessionLocal.begin() as session:
            for role in ("admin", "customer"):
                session.add(
                    User(
                        email=f"{role}@example.com",
                        password_hash=password_hasher.hash("Demo1234!"),
                        is_admin=role == "admin",
                    )
                )
            seed(session)


if __name__ == "__main__":
    os.environ["JWT_SECRET_KEY"] = secrets.token_urlsafe(48)
    initialize()
    app.mount("/", Frontend(directory="dist", html=True))
    uvicorn.run(app, host="0.0.0.0", port=8000)
