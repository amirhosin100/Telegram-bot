import os


def env_bool(name: str, default: bool = False) -> bool:
    """Read an environment variable as a boolean (1/true/yes/on)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def env_int_set(name: str) -> frozenset[int]:
    """Read a comma-separated environment variable as a set of integers.

    A missing or empty variable gives an empty set; blank items are ignored.
    """
    values: set[int] = set()
    for item in os.environ.get(name, "").split(","):
        item = item.strip()
        if not item:
            continue
        try:
            values.add(int(item))
        except ValueError as exc:
            raise ValueError(
                f"{name} must be a comma-separated list of integers, got {item!r}"
            ) from exc
    return frozenset(values)
