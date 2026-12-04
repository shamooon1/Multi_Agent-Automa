"""Infrastructure resilience: timeout policy, retry, and toolkit breaker.

These retries are *infrastructure* retries. They never consume the worker's
semantic schema-correction budget, which lives in the worker subgraph.
"""

import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Tuple, TypeVar

from engine.gateway.exceptions import (
    CircuitBreakerOpenError,
    ToolRateLimitError,
    ToolTimeoutError,
    ToolTransientError,
)

T = TypeVar("T")

TRANSIENT_EXCEPTIONS: Tuple[type, ...] = (
    ToolTimeoutError,
    ToolRateLimitError,
    ToolTransientError,
    TimeoutError,
)


@dataclass
class RetryPolicy:
    """Bounded exponential backoff with proportional jitter.

    ``timeout_seconds`` is applied by the Composio HTTP client when the
    gateway is constructed; no background thread is used to race calls.
    """

    max_attempts: int = 3
    base_delay: float = 0.05
    max_delay: float = 1.0
    jitter_ratio: float = 0.25
    timeout_seconds: float = 10.0
    sleep: Callable[[float], None] = field(default=time.sleep)
    random_fn: Callable[[], float] = field(default_factory=lambda: random.random)

    def delay_for(self, attempt: int) -> float:
        """Delay before retry ``attempt`` (attempt starts at 1)."""

        delay = min(self.max_delay, self.base_delay * (2 ** (attempt - 1)))
        return delay * (1 + self.random_fn() * self.jitter_ratio)


@dataclass
class _BreakerState:
    failures: int = 0
    opened_at: Optional[float] = None
    half_open: bool = False


class CircuitBreaker:
    """Per-toolkit circuit breaker keyed by toolkit slug."""

    def __init__(
        self,
        failure_threshold: int = 3,
        reset_timeout: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.failure_threshold = failure_threshold
        self.reset_timeout = reset_timeout
        self._clock = clock
        self._states: Dict[str, _BreakerState] = {}

    def _state(self, toolkit: str) -> _BreakerState:
        return self._states.setdefault(toolkit, _BreakerState())

    def before_call(self, toolkit: str) -> None:
        """Fail fast when the toolkit breaker is open."""

        state = self._state(toolkit)
        if state.opened_at is None:
            return
        if self._clock() - state.opened_at < self.reset_timeout:
            raise CircuitBreakerOpenError(
                f"circuit breaker open for toolkit {toolkit!r}"
            )
        state.opened_at = None
        state.half_open = True

    def record_success(self, toolkit: str) -> None:
        self._states[toolkit] = _BreakerState()

    def record_failure(self, toolkit: str) -> None:
        state = self._state(toolkit)
        state.failures += 1
        if state.half_open or state.failures >= self.failure_threshold:
            state.opened_at = self._clock()
            state.half_open = False

    def is_open(self, toolkit: str) -> bool:
        state = self._state(toolkit)
        if state.opened_at is None:
            return False
        if self._clock() - state.opened_at >= self.reset_timeout:
            return False
        return True


def call_with_retry(
    operation: Callable[[], T],
    *,
    toolkit: str,
    policy: Optional[RetryPolicy] = None,
    breaker: Optional[CircuitBreaker] = None,
) -> T:
    """Run a provider call with bounded transient retries and a breaker."""

    policy = policy or RetryPolicy()
    breaker = breaker or CircuitBreaker()

    for attempt in range(1, policy.max_attempts + 1):
        breaker.before_call(toolkit)
        try:
            result = operation()
        except TRANSIENT_EXCEPTIONS as exc:
            breaker.record_failure(toolkit)
            if attempt >= policy.max_attempts:
                raise
            policy.sleep(policy.delay_for(attempt))
            continue
        except Exception:
            # Permanent/semantic errors are not breaker or retry events.
            raise
        breaker.record_success(toolkit)
        return result

    raise ToolTransientError("retry loop exhausted")
