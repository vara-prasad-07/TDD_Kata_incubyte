"""Provision an administrator locally without changing public registration."""

from getpass import getpass

from sqlalchemy import select

from app.db import SessionLocal
from app.models import User
from app.schemas.auth import RegisterRequest
from app.services.auth import password_hasher


def create_admin(email, password):
    details = RegisterRequest(email=email, password=password)
    with SessionLocal.begin() as session:
        if session.scalar(select(User.id).where(User.email == details.email)):
            raise ValueError("Account already exists. No changes made.")
        session.add(
            User(
                email=details.email,
                password_hash=password_hasher.hash(details.password.get_secret_value()),
                is_admin=True,
            )
        )


if __name__ == "__main__":
    email = input("Admin email: ").strip()
    password = getpass("Password: ")
    if password != getpass("Confirm password: "):
        raise SystemExit("Passwords did not match.")
    try:
        create_admin(email, password)
    except ValueError:
        raise SystemExit(
            "Enter a new valid email and a 6–128 character password."
        ) from None
    print("Administrator created.")
