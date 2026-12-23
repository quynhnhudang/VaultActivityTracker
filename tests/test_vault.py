import pytest

from tests.fakes import VAULT, FakeChain
from vault_tracker.chain.interface import ChainError
from vault_tracker.vault import ensure_chain_id, read_vault_info

ASSET = "0x" + "cd" * 20
MORPHO = "0x" + "ee" * 20

CALLS = {
    (VAULT, "name"): "Test Vault",
    (VAULT, "symbol"): "tVLT",
    (VAULT, "decimals"): 18,
    (VAULT, "asset"): ASSET,
    (VAULT, "MORPHO"): MORPHO,
    (ASSET, "name"): "Test Coin",
    (ASSET, "symbol"): "TC",
    (ASSET, "decimals"): 6,
}


def test_reads_vault_and_asset_metadata_at_one_block() -> None:
    chain = FakeChain(finalized=500, calls=CALLS)
    info = read_vault_info(chain, VAULT, block_number=500)
    assert (info.vault.symbol, info.vault.decimals) == ("tVLT", 18)
    assert (info.asset.address, info.asset.symbol, info.asset.decimals) == (ASSET, "TC", 6)
    assert info.morpho == MORPHO
    assert set(chain.call_blocks) == {500}  # correctness rule 6: same block for all reads


def test_morpho_is_none_when_function_missing() -> None:
    calls = {k: v for k, v in CALLS.items() if k != (VAULT, "MORPHO")}
    info = read_vault_info(FakeChain(finalized=1, calls=calls), VAULT, block_number=1)
    assert info.morpho is None


def test_chain_id_mismatch_is_rejected() -> None:
    with pytest.raises(ChainError, match="chain 5"):
        ensure_chain_id(FakeChain(finalized=1, chain_id=5), expected=1)
