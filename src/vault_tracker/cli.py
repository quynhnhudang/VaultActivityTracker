"""Command-line entry point: `vault-tracker inspect` and `vault-tracker find-deposit`."""

import argparse
import json
import logging
import sys
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from web3 import Web3

from vault_tracker.chain.interface import ChainError, ChainReader, RawLog
from vault_tracker.chain.web3_chain import Web3Chain
from vault_tracker.config import Settings
from vault_tracker.decoding import decode_deposit
from vault_tracker.scan import find_latest_deposit
from vault_tracker.units import format_units
from vault_tracker.vault import VaultInfo, ensure_chain_id, read_vault_info


def _quiet_http_loggers() -> None:
    # web3 and urllib3 log request details (including the endpoint URL) at DEBUG.
    for name in ("web3", "urllib3"):
        logging.getLogger(name).setLevel(logging.WARNING)


def _utc(timestamp: int) -> str:
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat()


def _print_vault_info(info: VaultInfo) -> None:
    print(f"Read at finalized block {info.block_number}")
    print(f"  vault    {info.vault.address}")
    print(f"  name()       {info.vault.name}")
    print(f"  symbol()     {info.vault.symbol}")
    print(f"  decimals()   {info.vault.decimals}   (share token)")
    print(f"  asset()      {info.asset.address}")
    print(f"    name       {info.asset.name}")
    print(f"    symbol     {info.asset.symbol}")
    print(f"    decimals   {info.asset.decimals}")
    print(f"  MORPHO()     {info.morpho or 'not available'}")


def raw_log_to_json(log: RawLog, block_timestamp: int, chain_id: int) -> dict[str, object]:
    """Serialize the raw (undecoded) log exactly as the RPC returned it."""
    return {
        "chain_id": chain_id,
        "address": log.address,
        "topics": [Web3.to_hex(t) for t in log.topics],
        "data": Web3.to_hex(log.data),
        "block_number": log.block_number,
        "block_timestamp": block_timestamp,
        "tx_hash": Web3.to_hex(log.tx_hash),
        "log_index": log.log_index,
    }


def cmd_inspect(chain: ChainReader, settings: Settings) -> int:
    block = chain.finalized_block_number()
    _print_vault_info(read_vault_info(chain, settings.vault_address, block))
    return 0


def cmd_find_deposit(
    chain: ChainReader, settings: Settings, max_requests: int, save_fixture: Path | None
) -> int:
    finalized = chain.finalized_block_number()
    info = read_vault_info(chain, settings.vault_address, finalized)
    batch = settings.log_batch_size
    print(
        f"Scanning back from finalized block {finalized}: up to {max_requests} "
        f"eth_getLogs requests of {batch} blocks (at most {max_requests * batch} blocks)."
    )
    result = find_latest_deposit(chain, settings.vault_address, finalized, batch, max_requests)
    if result.log is None:
        print(
            f"No Deposit found after {result.requests_made} requests "
            f"(scanned down to block {result.lowest_block_scanned})."
        )
        return 1

    event = decode_deposit(result.log)
    timestamp = chain.get_block_timestamp(event.block_number)
    a, s = info.asset, info.vault
    print(f"Found after {result.requests_made} request(s).\n")
    print(f"  tx hash      {event.tx_hash}")
    print(f"  explorer     https://etherscan.io/tx/{event.tx_hash}")
    print(f"  block        {event.block_number}  ({_utc(timestamp)})")
    print(f"  log index    {event.log_index}")
    print(f"  sender       {event.sender}")
    print(f"  owner        {event.owner}")
    print(f"  assets       {event.assets}  = {format_units(event.assets, a.decimals)} {a.symbol}")
    print(f"  shares       {event.shares}  = {format_units(event.shares, s.decimals)} {s.symbol}")

    if save_fixture is not None:
        payload = raw_log_to_json(result.log, timestamp, settings.chain_id)
        save_fixture.write_text(json.dumps(payload, indent=2) + "\n")
        print(f"\nSaved raw log to {save_fixture}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vault-tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("inspect", help="read vault and asset metadata at the finalized block")
    find = sub.add_parser("find-deposit", help="find and decode the latest finalized Deposit")
    find.add_argument("--max-requests", type=int, default=20)
    find.add_argument("--save-fixture", type=Path, default=None)
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO)
    _quiet_http_loggers()

    try:
        settings = Settings()  # type: ignore[call-arg]  # values come from the environment
        chain = Web3Chain(settings.rpc_url, retry_policy=settings.retry_policy())
        ensure_chain_id(chain, settings.chain_id)
        if args.command == "inspect":
            return cmd_inspect(chain, settings)
        return cmd_find_deposit(chain, settings, args.max_requests, args.save_fixture)
    except ValidationError as exc:
        print(f"Configuration error:\n{exc}", file=sys.stderr)
        return 2
    except ChainError as exc:
        print(f"Chain error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
