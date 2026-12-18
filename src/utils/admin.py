from collections.abc import Collection


def is_admin_id(telegram_id: int, admin_ids: Collection[int]) -> bool:
    """Return True if ``telegram_id`` is one of the configured admin IDs."""
    return telegram_id in admin_ids
