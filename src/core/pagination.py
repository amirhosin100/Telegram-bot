"""Reusable pagination for Telegram inline keyboards.

Typical use inside a handler::

    page = await paginate(
        lambda offset, limit: fetch_rows(offset, limit),   # -> (rows, total_count)
        page=callback_data.page,
    )
    rows = [[button_for(item)] for item in page.items]
    if nav := pagination_row(page, callback_for=pack_page, noop_callback=pack_noop):
        rows.append(nav)

``paginate`` clamps out-of-range page numbers (for example after the last item
of the last page was deleted), so callers never have to handle that case.
Page numbers are zero-based everywhere; only the on-screen indicator is 1-based.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from aiogram.types import InlineKeyboardButton

DEFAULT_PAGE_SIZE = 6


@dataclass(frozen=True, slots=True)
class Page[T]:
    """One page of results plus everything needed to draw navigation."""

    items: Sequence[T]
    number: int  # zero-based
    size: int
    total: int

    @property
    def pages(self) -> int:
        return max(math.ceil(self.total / self.size), 1)

    @property
    def has_prev(self) -> bool:
        return self.number > 0

    @property
    def has_next(self) -> bool:
        return self.number < self.pages - 1

    @property
    def is_empty(self) -> bool:
        return self.total == 0


async def paginate[T](
    fetch: Callable[[int, int], Awaitable[tuple[Sequence[T], int]]],
    *,
    page: int = 0,
    size: int = DEFAULT_PAGE_SIZE,
) -> Page[T]:
    """Load one page. ``fetch(offset, limit)`` must return ``(items, total_count)``."""
    number = max(page, 0)
    items, total = await fetch(number * size, size)

    last = max(math.ceil(total / size), 1) - 1
    if number > last:  # the requested page no longer exists: fall back to the last one
        number = last
        items, total = await fetch(number * size, size)

    return Page(items=items, number=number, size=size, total=total)


def pagination_row(
    page: Page,
    *,
    callback_for: Callable[[int], str],
    noop_callback: str,
) -> list[InlineKeyboardButton]:
    """Build the ``◀️ Prev | 2 / 5 | Next ▶️`` row (empty when there is one page).

    ``callback_for(page_number)`` returns the packed callback data that opens that
    page; ``noop_callback`` is used by the (non-interactive) page indicator.
    """
    if page.pages <= 1:
        return []

    row: list[InlineKeyboardButton] = []
    if page.has_prev:
        row.append(InlineKeyboardButton(text="◀️ Prev", callback_data=callback_for(page.number - 1)))
    row.append(InlineKeyboardButton(text=f"{page.number + 1} / {page.pages}", callback_data=noop_callback))
    if page.has_next:
        row.append(InlineKeyboardButton(text="Next ▶️", callback_data=callback_for(page.number + 1)))
    return row
