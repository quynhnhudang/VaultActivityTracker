"""Retry a single chain request with exponential backoff and jitter.

Only the failed request is retried, never a whole command. When attempts run
out, a `ChainError` is raised: the caller stops; nothing is skipped.
"""

import logging
import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from vault_tracker.chain.interface import ChainError

logger = logging.getLogger(__name__)

JITTER_LOW = 0.75
JITTER_HIGH = 1.25


def random_jitter() -> float:
    """A factor in [0.75, 1.25]: spreads retries out so they don't arrive in lockstep."""
    return random.uniform(JITTER_LOW, JITTER_HIGH)


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 5  # total tries, including the first
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        if not 0 < self.base_delay_seconds <= self.max_delay_seconds:
            raise ValueError("need 0 < base_delay_seconds <= max_delay_seconds")

    def delay_for(self, retry_number: int, jitter: float) -> float:
        """Delay before retry `retry_number` (1 = first retry): base * 2^(n-1) * jitter,
        capped at max_delay_seconds. With the defaults: ~1 s, ~2 s, ~4 s, ~8 s."""
        exponential = self.base_delay_seconds * 2 ** (retry_number - 1)
        return min(self.max_delay_seconds, exponential * jitter)


def retry_call[T](
    operation: Callable[[], T],
    *,
    label: str,
    policy: RetryPolicy,
    is_retryable: Callable[[Exception], bool],
    describe_error: Callable[[Exception], str],
    sleep: Callable[[float], None] = time.sleep,
    jitter: Callable[[], float] = random_jitter,
) -> T:
    """Run `operation`; on a retryable error, wait and try again.

    `describe_error` must return a message that is safe to log (redacted).
    `sleep` and `jitter` are parameters so tests run instantly and deterministically.
    """
    attempt = 1
    while True:
        try:
            return operation()
        except Exception as exc:
            message = describe_error(exc)
            if not is_retryable(exc):
                raise ChainError(f"{label}: {message}") from None
            if attempt >= policy.max_attempts:
                raise ChainError(f"{label}: gave up after {attempt} attempts: {message}") from None
            delay = policy.delay_for(attempt, jitter())
            logger.warning(
                "%s failed (attempt %d/%d), retrying in %.2fs: %s",
                label,
                attempt,
                policy.max_attempts,
                delay,
                message,
            )
            sleep(delay)
            attempt += 1
