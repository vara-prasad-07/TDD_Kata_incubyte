"""Shared bounds for list endpoints."""

from pydantic import BaseModel, Field


DEFAULT_PAGE_SIZE = 20


class PageRequest(BaseModel):
    page: int | None = Field(default=None, ge=1, le=2_147_483_647)
    page_size: int | None = Field(default=None, ge=1, le=100)

    @property
    def paged(self) -> bool:
        return self.page is not None or self.page_size is not None

    @property
    def bounds(self) -> tuple[int, int]:
        return self.page or 1, self.page_size or DEFAULT_PAGE_SIZE


class Page(BaseModel):
    total: int
    page: int
    page_size: int
