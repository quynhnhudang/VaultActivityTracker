"""Turn raw logs into typed events. Amounts stay as Python `int` (never float)."""

from dataclasses import dataclass

from hexbytes import HexBytes
from web3 import Web3

from vault_tracker.chain.abi import DEPOSIT_TOPIC, EVENTS_ABI
from vault_tracker.chain.interface import RawLog

# Used only as an ABI codec. Web3() attaches a lazy default provider, but decoding
# never sends a request, so it is never contacted and no network is needed.
_events = Web3().eth.contract(abi=EVENTS_ABI).events


@dataclass(frozen=True)
class DepositEvent:
    tx_hash: str  # 0x-prefixed lowercase hex
    log_index: int
    block_number: int
    sender: str  # checksummed
    owner: str  # checksummed
    assets: int  # raw asset units
    shares: int  # raw share units


def decode_deposit(log: RawLog) -> DepositEvent:
    if not log.topics or log.topics[0] != DEPOSIT_TOPIC:
        raise ValueError("log is not a Deposit event")
    decoded = _events.Deposit().process_log(
        {
            "address": log.address,
            "topics": [HexBytes(t) for t in log.topics],
            "data": HexBytes(log.data),
            "blockNumber": log.block_number,
            "transactionHash": HexBytes(log.tx_hash),
            "logIndex": log.log_index,
            # Required by web3's log type but irrelevant to decoding.
            "blockHash": HexBytes(b"\x00" * 32),
            "transactionIndex": 0,
        }
    )
    args = decoded["args"]
    return DepositEvent(
        tx_hash=Web3.to_hex(log.tx_hash),
        log_index=log.log_index,
        block_number=log.block_number,
        sender=Web3.to_checksum_address(args["sender"]),
        owner=Web3.to_checksum_address(args["owner"]),
        assets=int(args["assets"]),
        shares=int(args["shares"]),
    )
