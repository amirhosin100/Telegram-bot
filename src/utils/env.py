import os


def env_bool(name: str, default: bool = False) -> bool:
    """Read an environment variable as a boolean (1/true/yes/on)."""
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}
