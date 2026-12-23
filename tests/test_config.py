from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from vault_tracker.config import Settings

SECRET_URL = "https://mainnet.example.io/v3/SECRETKEY1234567890"
VAULT = "0x8eb67a509616cd6a7c1b3c8c21d48ff57df3d458"


def make(**overrides: Any) -> Settings:
    values: dict[str, Any] = {"rpc_url": SECRET_URL, "vault_address": VAULT}
    values.update(overrides)
    # _env_file=None: tests must never read the developer's real .env file.
    # `_env_file` is a real pydantic-settings init option, but not in its type stubs.
    return Settings(_env_file=None, **values)  # type: ignore[call-arg]


def test_rpc_url_hidden_from_repr_and_str() -> None:
    settings = make()
    assert "SECRETKEY" not in repr(settings)
    assert "SECRETKEY" not in str(settings)
    assert isinstance(settings.rpc_url, SecretStr)
    assert settings.rpc_url.get_secret_value() == SECRET_URL


def test_defaults_and_checksummed_vault() -> None:
    settings = make()
    assert settings.chain_id == 1
    assert settings.log_batch_size == 5000
    assert settings.vault_address == "0x8eB67A509616cd6A7c1B3c8C21D48FF57df3d458"


def test_invalid_rpc_url_error_does_not_echo_value() -> None:
    bad = "wss://mainnet.example.io/v3/SECRETKEY1234567890"
    with pytest.raises(ValidationError) as excinfo:
        make(rpc_url=bad)
    assert "SECRETKEY" not in str(excinfo.value)


def test_invalid_vault_address_rejected() -> None:
    with pytest.raises(ValidationError):
        make(vault_address="0x1234")


def test_batch_size_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        make(log_batch_size=0)


def test_retry_settings_build_policy() -> None:
    policy = make(rpc_max_attempts=7, rpc_backoff_max_seconds=12).retry_policy()
    assert (policy.max_attempts, policy.base_delay_seconds, policy.max_delay_seconds) == (
        7,
        1.0,
        12.0,
    )
    defaults = make().retry_policy()
    assert (defaults.max_attempts, defaults.max_delay_seconds) == (5, 30.0)


def test_retry_settings_validated() -> None:
    with pytest.raises(ValidationError):
        make(rpc_max_attempts=0)
    with pytest.raises(ValidationError):
        make(rpc_backoff_max_seconds=0.5)  # below the ~1 s starting delay
