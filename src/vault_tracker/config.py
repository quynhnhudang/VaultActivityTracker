"""Application settings, read from environment variables (and `.env` if present)."""

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from web3 import Web3

from vault_tracker.chain.retry import RetryPolicy


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        # Validation errors normally echo the offending input. The RPC URL may
        # contain an API key, so never include inputs in error messages.
        hide_input_in_errors=True,
    )

    # SecretStr keeps the value out of repr()/str() and therefore out of logs.
    # Call .get_secret_value() only where the URL is handed to the HTTP client.
    rpc_url: SecretStr
    chain_id: int = 1
    vault_address: str
    log_batch_size: int = Field(default=5000, gt=0)
    # Retries for rate limits (HTTP 429) and timeouts. Total tries per request,
    # and the cap on a single backoff delay (backoff starts at ~1 second).
    rpc_max_attempts: int = Field(default=5, ge=1)
    rpc_backoff_max_seconds: float = Field(default=30.0, ge=1.0)

    def retry_policy(self) -> RetryPolicy:
        return RetryPolicy(
            max_attempts=self.rpc_max_attempts,
            max_delay_seconds=self.rpc_backoff_max_seconds,
        )

    @field_validator("rpc_url")
    @classmethod
    def _rpc_url_is_http(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith(("https://", "http://")):
            raise ValueError("RPC_URL must start with https:// or http://")
        return value

    @field_validator("vault_address")
    @classmethod
    def _vault_address_is_valid(cls, value: str) -> str:
        if not Web3.is_address(value):
            raise ValueError("VAULT_ADDRESS is not a valid Ethereum address")
        return Web3.to_checksum_address(value)
