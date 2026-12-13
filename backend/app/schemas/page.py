"""Shared bounds for list endpoints."""

from pydantic import BaseModel, Field


class PageRequest(BaseModel):
    page: int | None = Field(default=None, ge=1, le=2_147_483_647)
    page_size: int | None = Field(default=None, ge=1, le=100)

    @property
    def paged(self):
        return self.page is not None or self.page_size is not None


class Page(BaseModel):
    total: int
    page: int
    page_size: int
