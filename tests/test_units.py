import pytest

from vault_tracker.units import format_units


@pytest.mark.parametrize(
    ("raw", "decimals", "expected"),
    [
        (0, 6, "0"),
        (1, 6, "0.000001"),
        (1_500_000, 6, "1.5"),
        (1_000_000, 6, "1"),
        (123, 0, "123"),
        (-2_500_000, 6, "-2.5"),
        (
            2**256 - 1,
            18,
            "115792089237316195423570985008687907853269984665640564039457.584007913129639935",
        ),
    ],
)
def test_format_units_is_exact(raw: int, decimals: int, expected: str) -> None:
    assert format_units(raw, decimals) == expected


def test_negative_decimals_rejected() -> None:
    with pytest.raises(ValueError):
        format_units(1, -1)
