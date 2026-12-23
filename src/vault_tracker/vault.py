"""Read identifying metadata from the vault and its underlying asset."""

from dataclasses import dataclass

from vault_tracker.chain.interface import ChainError, ChainReader


@dataclass(frozen=True)
class TokenInfo:
    address: str
    name: str
    symbol: str
    decimals: int


@dataclass(frozen=True)
class VaultInfo:
    block_number: int  # every value below was read at this block
    vault: TokenInfo  # the vault itself is the share token
    asset: TokenInfo
    morpho: str | None  # None if the contract has no MORPHO() function


def _read_token(chain: ChainReader, address: str, block_number: int) -> TokenInfo:
    return TokenInfo(
        address=address,
        name=str(chain.call_function(address, "name", block_number)),
        symbol=str(chain.call_function(address, "symbol", block_number)),
        decimals=int(chain.call_function(address, "decimals", block_number)),
    )


def read_vault_info(chain: ChainReader, vault_address: str, block_number: int) -> VaultInfo:
    """Read all metadata at one block, so the values are mutually consistent."""
    vault = _read_token(chain, vault_address, block_number)
    asset_address = str(chain.call_function(vault_address, "asset", block_number))
    asset = _read_token(chain, asset_address, block_number)
    try:
        morpho: str | None = str(chain.call_function(vault_address, "MORPHO", block_number))
    except ChainError:
        morpho = None  # not a MetaMorpho vault (or the call reverted)
    return VaultInfo(block_number=block_number, vault=vault, asset=asset, morpho=morpho)


def ensure_chain_id(chain: ChainReader, expected: int) -> None:
    actual = chain.chain_id()
    if actual != expected:
        raise ChainError(f"RPC is on chain {actual}, but CHAIN_ID is {expected}")
