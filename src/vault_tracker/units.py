"""Exact conversion of raw token amounts to human-readable decimal strings."""


def format_units(raw: int, decimals: int) -> str:
    """Format `raw` base units as a decimal string with integer math only.

    Exact (no rounding); trailing fractional zeros are trimmed.
    format_units(1_500_000, 6) == "1.5"; format_units(5, 0) == "5".
    """
    if decimals < 0:
        raise ValueError("decimals must be >= 0")
    sign = "-" if raw < 0 else ""
    whole, fraction = divmod(abs(raw), 10**decimals)
    if decimals == 0 or fraction == 0:
        return f"{sign}{whole}"
    fraction_text = str(fraction).rjust(decimals, "0").rstrip("0")
    return f"{sign}{whole}.{fraction_text}"
