def safe_handler(value: str) -> str:
    """Return a safe normalized repository value."""
    return value.strip().casefold()
