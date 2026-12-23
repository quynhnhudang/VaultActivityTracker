"""The boundary between this project and the blockchain.

Everything outside `chain/` talks to the chain only through `ChainReader`, so
tests can substitute an in-memory fake and never touch the network.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Protocol


class ChainError(Exception):
    """A chain request failed. The message is already stripped of the RPC URL."""


@dataclass(frozen=True)
class RawLog:
    """One undecoded event log, in a provider-independent shape."""

    address: str  # checksummed contract address that emitted the log
    topics: tuple[bytes, ...]
    data: bytes
    block_number: int
    tx_hash: bytes
    log_index: int


class ChainReader(Protocol):
    """Read-only chain access. Any class with these methods satisfies it."""

    def chain_id(self) -> int: ...

    def finalized_block_number(self) -> int: ...

    def get_block_timestamp(self, block_number: int) -> int: ...

    def get_logs(
        self, address: str, topic0s: Sequence[bytes], from_block: int, to_block: int
    ) -> list[RawLog]:
        """Logs from `address` in [from_block, to_block] (inclusive) whose first
        topic is any of `topic0s`."""
        ...

    def call_function(self, address: str, function_name: str, block_number: int) -> Any:
        """Call a no-argument view function from `VIEW_FUNCTIONS_ABI` at a fixed block."""
        ...
