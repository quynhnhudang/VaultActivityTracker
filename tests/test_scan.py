import pytest

from tests.fakes import VAULT, FakeChain, make_deposit_log
from vault_tracker.scan import backward_windows, find_latest_deposit


def test_windows_are_contiguous_without_gaps_or_overlaps() -> None:
    windows = list(backward_windows(end_block=10_000, batch_size=3_000, max_windows=10))
    assert windows == [(7_001, 10_000), (4_001, 7_000), (1_001, 4_000), (0, 1_000)]
    covered = [b for lo, hi in windows for b in range(lo, hi + 1)]
    assert sorted(covered) == list(range(0, 10_001))  # every block exactly once


def test_windows_respect_max_windows_and_floor() -> None:
    assert list(backward_windows(100, 10, max_windows=2)) == [(91, 100), (81, 90)]
    assert list(backward_windows(100, 30, max_windows=9, floor_block=50)) == [(71, 100), (50, 70)]


def test_windows_reject_non_positive_sizes() -> None:
    with pytest.raises(ValueError):
        list(backward_windows(100, 0, 5))


def test_ignores_deposits_above_finalized_block() -> None:
    finalized = 1_000
    chain = FakeChain(
        finalized=finalized,
        logs=[make_deposit_log(block_number=900), make_deposit_log(block_number=1_005)],
    )
    result = find_latest_deposit(chain, VAULT, finalized, batch_size=500, max_requests=5)
    assert result.log is not None
    assert result.log.block_number == 900
    assert all(hi <= finalized for _, hi in chain.get_logs_requests)


def test_returns_latest_deposit_in_first_window_that_has_one() -> None:
    chain = FakeChain(
        finalized=1_000,
        logs=[
            make_deposit_log(block_number=300),
            make_deposit_log(block_number=450, log_index=1),
            make_deposit_log(block_number=450, log_index=5),
        ],
    )
    result = find_latest_deposit(chain, VAULT, 1_000, batch_size=200, max_requests=10)
    assert result.log is not None
    assert (result.log.block_number, result.log.log_index) == (450, 5)
    assert chain.get_logs_requests == [(801, 1_000), (601, 800), (401, 600)]
    assert result.requests_made == 3


def test_stops_at_request_cap_and_reports_nothing_found() -> None:
    chain = FakeChain(finalized=1_000, logs=[make_deposit_log(block_number=10)])
    result = find_latest_deposit(chain, VAULT, 1_000, batch_size=100, max_requests=3)
    assert result.log is None
    assert result.requests_made == 3
    assert result.lowest_block_scanned == 701


def test_ignores_logs_from_other_contracts() -> None:
    other = "0x" + "ab" * 20
    chain = FakeChain(finalized=100, logs=[make_deposit_log(block_number=50, address=other)])
    result = find_latest_deposit(chain, VAULT, 100, batch_size=100, max_requests=1)
    assert result.log is None
