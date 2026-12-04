from django.test import SimpleTestCase

from engine.gateway.exceptions import (
    CircuitBreakerOpenError,
    ToolPermanentError,
    ToolRateLimitError,
    ToolTimeoutError,
    ToolTransientError,
)
from engine.gateway.resilience import (
    CircuitBreaker,
    RetryPolicy,
    call_with_retry,
)


class RetryPolicyTests(SimpleTestCase):
    def test_timeout_and_429_are_retried_as_infrastructure_errors(self):
        attempts = []
        sleeps = []
        policy = RetryPolicy(
            max_attempts=3,
            base_delay=0.01,
            jitter_ratio=0.0,
            sleep=sleeps.append,
            random_fn=lambda: 0.0,
        )

        def operation():
            attempts.append(len(attempts) + 1)
            if len(attempts) == 1:
                raise ToolTimeoutError("provider timed out")
            if len(attempts) == 2:
                raise ToolRateLimitError("429")
            return "ok"

        result = call_with_retry(
            operation,
            toolkit="github",
            policy=policy,
            breaker=CircuitBreaker(failure_threshold=10),
        )

        self.assertEqual(result, "ok")
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len(sleeps), 2)

    def test_permanent_error_is_not_retried(self):
        attempts = []

        def operation():
            attempts.append(1)
            raise ToolPermanentError("bad request")

        with self.assertRaises(ToolPermanentError):
            call_with_retry(
                operation,
                toolkit="github",
                policy=RetryPolicy(max_attempts=3, sleep=lambda _: None),
                breaker=CircuitBreaker(failure_threshold=10),
            )
        self.assertEqual(len(attempts), 1)


class CircuitBreakerTests(SimpleTestCase):
    def test_breaker_opens_after_repeated_transient_failures(self):
        now = [100.0]
        breaker = CircuitBreaker(
            failure_threshold=2,
            reset_timeout=30.0,
            clock=lambda: now[0],
        )
        policy = RetryPolicy(max_attempts=1, sleep=lambda _: None)
        attempts = []

        def failing():
            attempts.append(1)
            raise ToolTransientError("503")

        for _ in range(2):
            with self.assertRaises(ToolTransientError):
                call_with_retry(
                    failing, toolkit="github", policy=policy, breaker=breaker
                )

        self.assertTrue(breaker.is_open("github"))
        with self.assertRaises(CircuitBreakerOpenError):
            call_with_retry(
                failing, toolkit="github", policy=policy, breaker=breaker
            )
        self.assertEqual(len(attempts), 2)

    def test_breaker_half_opens_after_reset_and_closes_on_success(self):
        now = [100.0]
        breaker = CircuitBreaker(
            failure_threshold=1,
            reset_timeout=30.0,
            clock=lambda: now[0],
        )

        def failing():
            raise ToolTransientError("503")

        with self.assertRaises(ToolTransientError):
            call_with_retry(
                failing,
                toolkit="github",
                policy=RetryPolicy(max_attempts=1, sleep=lambda _: None),
                breaker=breaker,
            )

        self.assertTrue(breaker.is_open("github"))
        now[0] = 131.0
        self.assertFalse(breaker.is_open("github"))
        result = call_with_retry(
            lambda: "ok",
            toolkit="github",
            policy=RetryPolicy(max_attempts=1, sleep=lambda _: None),
            breaker=breaker,
        )
        self.assertEqual(result, "ok")
        self.assertFalse(breaker.is_open("github"))
