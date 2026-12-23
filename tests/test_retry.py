import logging

import pytest

from vault_tracker.chain.interface import ChainError
from vault_tracker.chain.retry import RetryPolicy, retry_call


class Retryable(Exception):
    pass


class Fatal(Exception):
    pass


class FlakyOperation:
    """Raises the given errors in order, then returns "ok"."""

    def __init__(self, errors: list[Exception]) -> None:
        self.errors = list(errors)
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return "ok"


def run(
    operation: FlakyOperation, policy: RetryPolicy, sleeps: list[float], jitter: float = 1.0
) -> str:
    return retry_call(
        operation,
        label="eth_test",
        policy=policy,
        is_retryable=lambda exc: isinstance(exc, Retryable),
        describe_error=lambda exc: f"{type(exc).__name__}: {exc}".replace("SECRET", "[RPC_URL]"),
        sleep=sleeps.append,  # record delays instead of sleeping
        jitter=lambda: jitter,
    )


def test_succeeds_after_retryable_failures_with_exponential_delays() -> None:
    op = FlakyOperation([Retryable(), Retryable(), Retryable()])
    sleeps: list[float] = []
    assert run(op, RetryPolicy(max_attempts=5), sleeps) == "ok"
    assert op.calls == 4
    assert sleeps == [1.0, 2.0, 4.0]


def test_delay_is_capped_at_max_delay() -> None:
    op = FlakyOperation([Retryable()] * 5)
    sleeps: list[float] = []
    run(op, RetryPolicy(max_attempts=6, max_delay_seconds=5.0), sleeps)
    assert sleeps == [1.0, 2.0, 4.0, 5.0, 5.0]


def test_jitter_scales_delay() -> None:
    policy = RetryPolicy()
    assert policy.delay_for(1, 0.75) == 0.75
    assert policy.delay_for(1, 1.25) == 1.25
    assert policy.delay_for(3, 1.25) == 5.0


def test_gives_up_after_max_attempts_with_clear_error() -> None:
    op = FlakyOperation([Retryable("429 for SECRET")] * 10)
    sleeps: list[float] = []
    with pytest.raises(ChainError) as excinfo:
        run(op, RetryPolicy(max_attempts=3), sleeps)
    assert op.calls == 3  # exactly max_attempts tries, then stop
    assert len(sleeps) == 2
    message = str(excinfo.value)
    assert "eth_test: gave up after 3 attempts" in message
    assert "SECRET" not in message
    assert excinfo.value.__suppress_context__  # original (unredacted) error hidden


def test_non_retryable_error_fails_immediately() -> None:
    op = FlakyOperation([Fatal("boom")])
    sleeps: list[float] = []
    with pytest.raises(ChainError, match="eth_test: Fatal: boom"):
        run(op, RetryPolicy(), sleeps)
    assert op.calls == 1
    assert sleeps == []


def test_each_retry_is_logged_without_secret(caplog: pytest.LogCaptureFixture) -> None:
    op = FlakyOperation([Retryable("429 for SECRET"), Retryable("429 for SECRET")])
    with caplog.at_level(logging.WARNING, logger="vault_tracker.chain.retry"):
        run(op, RetryPolicy(), [])
    assert len(caplog.records) == 2
    assert "attempt 1/5" in caplog.records[0].getMessage()
    assert "attempt 2/5" in caplog.records[1].getMessage()
    assert all("SECRET" not in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize(
    ("kwargs"),
    [
        {"max_attempts": 0},
        {"base_delay_seconds": 0},
        {"base_delay_seconds": 10, "max_delay_seconds": 5},
    ],
)
def test_invalid_policy_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        RetryPolicy(**kwargs)  # type: ignore[arg-type]
