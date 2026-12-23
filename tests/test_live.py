"""Optional tests against real Ethereum mainnet.

Deselected by default (see `addopts` in pyproject.toml); never run in CI.
Run with:  uv run pytest -m live
Needs RPC_URL in the environment or in .env.
"""

import json
from pathlib import Path

import pytest

from vault_tracker.chain.abi import DEPOSIT_TOPIC
from vault_tracker.chain.web3_chain import Web3Chain
from vault_tracker.cli import raw_log_to_json
from vault_tracker.config import Settings
from vault_tracker.vault import read_vault_info

pytestmark = pytest.mark.live

FIXTURE = Path(__file__).parent / "fixtures" / "real_deposit.json"


@pytest.fixture(scope="module")
def settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


@pytest.fixture(scope="module")
def chain(settings: Settings) -> Web3Chain:
    return Web3Chain(settings.rpc_url, retry_policy=settings.retry_policy())


def test_rpc_is_mainnet(chain: Web3Chain, settings: Settings) -> None:
    assert chain.chain_id() == settings.chain_id == 1


def test_reads_vault_metadata(chain: Web3Chain, settings: Settings) -> None:
    info = read_vault_info(chain, settings.vault_address, chain.finalized_block_number())
    assert info.vault.name
    assert info.asset.decimals >= 0


@pytest.mark.skipif(not FIXTURE.exists(), reason="no real deposit fixture saved yet")
def test_fixture_matches_chain(chain: Web3Chain) -> None:
    """The committed fixture is exactly what the chain returns for that log."""
    saved = json.loads(FIXTURE.read_text())
    block = saved["block_number"]
    logs = chain.get_logs(saved["address"], [DEPOSIT_TOPIC], block, block)
    match = [log for log in logs if log.log_index == saved["log_index"]]
    assert len(match) == 1
    fresh = raw_log_to_json(match[0], chain.get_block_timestamp(block), saved["chain_id"])
    assert fresh == saved
