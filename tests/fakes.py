"""An in-memory `ChainReader` for tests. No network access."""

from collections.abc import Sequence
from typing import Any

from eth_abi.abi import encode

from vault_tracker.chain.abi import DEPOSIT_TOPIC
from vault_tracker.chain.interface import ChainError, RawLog

VAULT = "0x8eB67A509616cd6A7c1B3c8C21D48FF57df3d458"


def address_topic(address: str) -> bytes:
    return encode(["address"], [address])


def make_deposit_log(
    block_number: int,
    log_index: int = 0,
    sender: str = "0x" + "11" * 20,
    owner: str = "0x" + "22" * 20,
    assets: int = 1_000_000,
    shares: int = 10**18,
    address: str = VAULT,
) -> RawLog:
    """A synthetic Deposit log, ABI-encoded with eth_abi."""
    return RawLog(
        address=address,
        topics=(DEPOSIT_TOPIC, address_topic(sender), address_topic(owner)),
        data=encode(["uint256", "uint256"], [assets, shares]),
        block_number=block_number,
        tx_hash=block_number.to_bytes(32, "big"),
        log_index=log_index,
    )


class FakeChain:
    def __init__(
        self,
        finalized: int,
        logs: Sequence[RawLog] = (),
        calls: dict[tuple[str, str], Any] | None = None,
        chain_id: int = 1,
    ) -> None:
        self.finalized = finalized
        self.logs = list(logs)
        self.calls = calls or {}
        self._chain_id = chain_id
        self.get_logs_requests: list[tuple[int, int]] = []
        self.call_blocks: list[int] = []

    def chain_id(self) -> int:
        return self._chain_id

    def finalized_block_number(self) -> int:
        return self.finalized

    def get_block_timestamp(self, block_number: int) -> int:
        return 1_700_000_000 + block_number * 12

    def get_logs(
        self, address: str, topic0s: Sequence[bytes], from_block: int, to_block: int
    ) -> list[RawLog]:
        self.get_logs_requests.append((from_block, to_block))
        return [
            log
            for log in self.logs
            if log.address == address
            and from_block <= log.block_number <= to_block
            and log.topics[0] in topic0s
        ]

    def call_function(self, address: str, function_name: str, block_number: int) -> Any:
        self.call_blocks.append(block_number)
        try:
            return self.calls[(address, function_name)]
        except KeyError:
            raise ChainError("execution reverted") from None
