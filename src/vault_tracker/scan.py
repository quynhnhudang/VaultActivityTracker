"""Find the most recent Deposit by scanning backwards from a block in fixed windows."""

from collections.abc import Iterator
from dataclasses import dataclass

from vault_tracker.chain.abi import DEPOSIT_TOPIC
from vault_tracker.chain.interface import ChainReader, RawLog


def backward_windows(
    end_block: int, batch_size: int, max_windows: int, floor_block: int = 0
) -> Iterator[tuple[int, int]]:
    """Yield inclusive (from_block, to_block) ranges going backwards from `end_block`.

    Ranges are contiguous and non-overlapping, each spans at most `batch_size`
    blocks, none goes below `floor_block`, and at most `max_windows` are yielded.
    """
    if batch_size <= 0 or max_windows <= 0:
        raise ValueError("batch_size and max_windows must be positive")
    to_block = end_block
    for _ in range(max_windows):
        if to_block < floor_block:
            return
        from_block = max(floor_block, to_block - batch_size + 1)
        yield from_block, to_block
        to_block = from_block - 1


@dataclass(frozen=True)
class ScanResult:
    log: RawLog | None  # latest Deposit found, or None
    requests_made: int
    lowest_block_scanned: int | None  # None if nothing was scanned


def find_latest_deposit(
    chain: ChainReader,
    vault_address: str,
    end_block: int,
    batch_size: int,
    max_requests: int,
) -> ScanResult:
    """Scan back from `end_block` and return the latest Deposit log, if any.

    Stops at the first window containing a Deposit. Never reads above `end_block`;
    callers pass the finalized block. Errors are raised, never skipped.
    """
    requests = 0
    lowest: int | None = None
    for from_block, to_block in backward_windows(end_block, batch_size, max_requests):
        logs = chain.get_logs(vault_address, [DEPOSIT_TOPIC], from_block, to_block)
        requests += 1
        lowest = from_block
        if logs:
            latest = max(logs, key=lambda log: (log.block_number, log.log_index))
            return ScanResult(log=latest, requests_made=requests, lowest_block_scanned=lowest)
    return ScanResult(log=None, requests_made=requests, lowest_block_scanned=lowest)
