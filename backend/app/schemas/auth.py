"""Authentication inputs and safe public account response contracts."""

from datetime import datetime
from typing import Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)


class EmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr = Field(max_length=254)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        # Treat account identifiers case-insensitively, including the local part.
        return value.lower()


class RegisterRequest(EmailRequest):
    password: SecretStr = Field(min_length=6, max_length=128)


class LoginRequest(EmailRequest):
    # Verify existing credentials without applying new-password policy.
    password: SecretStr = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class CurrentUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    is_admin: bool


class UserResponse(CurrentUserResponse):
    created_at: datetime
    verification_required: bool = True


class PasswordCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: SecretStr = Field(min_length=1, max_length=128)


class PasswordChange(PasswordCheck):
    new_password: SecretStr = Field(min_length=6, max_length=128)
    confirm_password: SecretStr = Field(min_length=6, max_length=128)

    @model_validator(mode="after")
    def check_passwords(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        if self.current_password == self.new_password:
            raise ValueError("Choose a different password.")
        return self


class EmailCode(EmailRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


class ResetPassword(EmailRequest):
    reset_token: SecretStr = Field(min_length=43, max_length=43)
    new_password: SecretStr = Field(min_length=6, max_length=128)
    confirm_password: SecretStr = Field(min_length=6, max_length=128)

    @model_validator(mode="after")
    def matching(self):
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self
