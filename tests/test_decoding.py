import json
from pathlib import Path
from typing import Any

import pytest
from web3 import Web3

from tests.fakes import make_deposit_log
from vault_tracker.chain.interface import RawLog
from vault_tracker.decoding import decode_deposit

MAX_UINT256 = 2**256 - 1


def test_decodes_synthetic_deposit_with_max_uint256() -> None:
    # Built with eth_abi, which web3 also uses, so this mainly checks our
    # plumbing and that the largest amounts stay exact ints. The real-deposit
    # test below is the independent check.
    log = make_deposit_log(block_number=7, log_index=3, assets=MAX_UINT256, shares=MAX_UINT256)
    event = decode_deposit(log)
    assert event.assets == MAX_UINT256
    assert event.shares == MAX_UINT256
    assert isinstance(event.assets, int)
    assert event.sender == Web3.to_checksum_address("0x" + "11" * 20)
    assert event.owner == Web3.to_checksum_address("0x" + "22" * 20)
    assert (event.block_number, event.log_index) == (7, 3)
    assert event.tx_hash == "0x" + "00" * 31 + "07"


def test_rejects_non_deposit_log() -> None:
    log = make_deposit_log(block_number=1)
    wrong = RawLog(
        address=log.address,
        topics=(b"\x00" * 32, *log.topics[1:]),
        data=log.data,
        block_number=log.block_number,
        tx_hash=log.tx_hash,
        log_index=log.log_index,
    )
    with pytest.raises(ValueError, match="not a Deposit"):
        decode_deposit(wrong)


# --- Real mainnet deposit -------------------------------------------------------
# The fixture is the raw log exactly as the RPC returned it (topics and data hex).
# The expected values were read by hand from Etherscan by the project owner, not
# produced by our decoder, so this test is independent of web3/eth_abi.

FIXTURE = Path(__file__).parent / "fixtures" / "real_deposit.json"

ETHERSCAN_EXPECTED: dict[str, Any] | None = None  # filled in once verified on Etherscan


def _load_fixture() -> RawLog:
    raw = json.loads(FIXTURE.read_text())
    return RawLog(
        address=raw["address"],
        topics=tuple(bytes.fromhex(t[2:]) for t in raw["topics"]),
        data=bytes.fromhex(raw["data"][2:]),
        block_number=raw["block_number"],
        tx_hash=bytes.fromhex(raw["tx_hash"][2:]),
        log_index=raw["log_index"],
    )


@pytest.mark.skipif(
    not FIXTURE.exists() or ETHERSCAN_EXPECTED is None,
    reason="awaiting real deposit fixture and Etherscan-verified expected values",
)
def test_decodes_real_mainnet_deposit() -> None:
    assert ETHERSCAN_EXPECTED is not None
    event = decode_deposit(_load_fixture())
    assert event.tx_hash == ETHERSCAN_EXPECTED["tx_hash"]
    assert event.block_number == ETHERSCAN_EXPECTED["block_number"]
    assert event.log_index == ETHERSCAN_EXPECTED["log_index"]
    assert event.sender == ETHERSCAN_EXPECTED["sender"]
    assert event.owner == ETHERSCAN_EXPECTED["owner"]
    assert event.assets == ETHERSCAN_EXPECTED["assets"]
    assert event.shares == ETHERSCAN_EXPECTED["shares"]
