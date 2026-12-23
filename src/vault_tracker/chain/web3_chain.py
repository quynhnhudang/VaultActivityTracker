"""`ChainReader` implemented with web3.py over an HTTP JSON-RPC endpoint."""

import time
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import urlsplit

import requests
from pydantic import SecretStr
from web3 import Web3
from web3.types import FilterParams

from vault_tracker.chain.abi import VIEW_FUNCTIONS_ABI
from vault_tracker.chain.interface import RawLog
from vault_tracker.chain.retry import RetryPolicy, random_jitter, retry_call

REDACTED = "[RPC_URL]"


def redact(text: str, rpc_url: str) -> str:
    """Remove the RPC URL, and its path and query (where API keys live), from `text`.

    Error messages from the HTTP stack can contain the full URL or only its path,
    e.g. "... for url: https://host/v3/KEY" or "... url: /v3/KEY".
    """
    parts = urlsplit(rpc_url)
    secrets = [rpc_url, parts.path, parts.query, parts.password or "", parts.username or ""]
    # Longest first, so the full URL is replaced before its path.
    for secret in sorted(secrets, key=len, reverse=True):
        if len(secret) > 1:  # ignore "" and "/", which would mangle any message
            text = text.replace(secret, REDACTED)
    return text


def is_retryable(exc: Exception) -> bool:
    """Retry only rate limits (HTTP 429) and timeouts. Everything else fails fast.

    "Range too large" errors are deliberately not retried here: retrying the same
    range cannot succeed. Splitting the range is a separate mechanism (stage 3).
    """
    if isinstance(exc, requests.exceptions.Timeout):
        return True
    if isinstance(exc, requests.exceptions.HTTPError):
        return exc.response is not None and exc.response.status_code == 429
    return False


class Web3Chain:
    def __init__(
        self,
        rpc_url: SecretStr,
        timeout_seconds: float = 30.0,
        retry_policy: RetryPolicy | None = None,
        sleep: Callable[[float], None] = time.sleep,
        jitter: Callable[[], float] = random_jitter,
    ) -> None:
        self._rpc_url = rpc_url.get_secret_value()
        self._retry_policy = retry_policy or RetryPolicy()
        self._sleep = sleep
        self._jitter = jitter
        provider = Web3.HTTPProvider(
            self._rpc_url,
            request_kwargs={"timeout": timeout_seconds},
            # Turn off web3's built-in retries: our retry policy lives in one place
            # (chain/retry.py), where it can be tested.
            exception_retry_configuration=None,
        )
        self._w3 = Web3(provider)

    def _request[T](self, label: str, operation: Callable[[], T]) -> T:
        """Run one RPC request with retries. Errors come out as redacted ChainError,
        raised `from None` so the unredacted original isn't in the traceback."""
        return retry_call(
            operation,
            label=label,
            policy=self._retry_policy,
            is_retryable=is_retryable,
            describe_error=lambda exc: redact(f"{type(exc).__name__}: {exc}", self._rpc_url),
            sleep=self._sleep,
            jitter=self._jitter,
        )

    def chain_id(self) -> int:
        return self._request("eth_chainId", lambda: int(self._w3.eth.chain_id))

    def finalized_block_number(self) -> int:
        return self._request(
            "eth_getBlockByNumber(finalized)",
            lambda: int(self._w3.eth.get_block("finalized")["number"]),
        )

    def get_block_timestamp(self, block_number: int) -> int:
        return self._request(
            f"eth_getBlockByNumber({block_number})",
            lambda: int(self._w3.eth.get_block(block_number)["timestamp"]),
        )

    def get_logs(
        self, address: str, topic0s: Sequence[bytes], from_block: int, to_block: int
    ) -> list[RawLog]:
        params: FilterParams = {
            "address": Web3.to_checksum_address(address),
            "topics": [[Web3.to_hex(t) for t in topic0s]],  # inner list = OR
            "fromBlock": from_block,
            "toBlock": to_block,
        }
        entries = self._request(
            f"eth_getLogs({from_block}-{to_block})", lambda: self._w3.eth.get_logs(params)
        )
        return [
            RawLog(
                address=Web3.to_checksum_address(entry["address"]),
                topics=tuple(bytes(t) for t in entry["topics"]),
                data=bytes(entry["data"]),
                block_number=int(entry["blockNumber"]),
                tx_hash=bytes(entry["transactionHash"]),
                log_index=int(entry["logIndex"]),
            )
            for entry in entries
        ]

    def call_function(self, address: str, function_name: str, block_number: int) -> Any:
        contract = self._w3.eth.contract(
            address=Web3.to_checksum_address(address), abi=VIEW_FUNCTIONS_ABI
        )
        return self._request(
            f"eth_call({function_name}@{block_number})",
            lambda: contract.functions[function_name]().call(block_identifier=block_number),
        )
