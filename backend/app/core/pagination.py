"""Offset pagination helpers.

List endpoints keep returning a JSON array (backwards compatible) and expose
pagination metadata through headers:

* ``X-Total-Count`` – total number of matching rows
* ``X-Limit`` / ``X-Offset`` – the window that was returned
"""

from dataclasses import dataclass

from fastapi import Query, Response


@dataclass(frozen=True)
class Page:
    limit: int
    offset: int


def pagination(default_limit: int = 50, max_limit: int = 200):
    def dependency(
        limit: int = Query(default=default_limit, ge=1, le=max_limit),
        offset: int = Query(default=0, ge=0),
    ) -> Page:
        return Page(limit=limit, offset=offset)

    return dependency


def set_pagination_headers(response: Response, *, total: int, page: Page) -> None:
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Limit"] = str(page.limit)
    response.headers["X-Offset"] = str(page.offset)
