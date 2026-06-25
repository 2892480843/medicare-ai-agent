"""P2 tests — async circuit breaker state machine (pure, no infra)."""
import asyncio
import unittest

from app.core.resilience import AsyncCircuitBreaker, CircuitOpenError


async def _boom():
    raise RuntimeError("dependency down")


async def _ok():
    return 7


class TestAsyncCircuitBreaker(unittest.IsolatedAsyncioTestCase):
    async def test_opens_after_fail_max_then_fast_fails(self):
        b = AsyncCircuitBreaker("t", fail_max=2, reset_timeout=10)
        for _ in range(2):
            with self.assertRaises(RuntimeError):
                await b.call(_boom)
        self.assertEqual(b.state, "open")
        # now fast-fails without calling the function
        with self.assertRaises(CircuitOpenError):
            await b.call(_boom)

    async def test_success_resets_failure_count(self):
        b = AsyncCircuitBreaker("t", fail_max=2, reset_timeout=10)
        with self.assertRaises(RuntimeError):
            await b.call(_boom)
        self.assertEqual(await b.call(_ok), 7)  # success
        # one failure again shouldn't open (counter was reset)
        with self.assertRaises(RuntimeError):
            await b.call(_boom)
        self.assertEqual(b.state, "closed")

    async def test_half_open_probe_success_closes(self):
        b = AsyncCircuitBreaker("t", fail_max=1, reset_timeout=0.05)
        with self.assertRaises(RuntimeError):
            await b.call(_boom)
        self.assertEqual(b.state, "open")
        await asyncio.sleep(0.06)
        self.assertEqual(b.state, "half_open")
        self.assertEqual(await b.call(_ok), 7)
        self.assertEqual(b.state, "closed")

    async def test_half_open_probe_failure_reopens(self):
        b = AsyncCircuitBreaker("t", fail_max=1, reset_timeout=0.05)
        with self.assertRaises(RuntimeError):
            await b.call(_boom)
        await asyncio.sleep(0.06)
        self.assertEqual(b.state, "half_open")
        with self.assertRaises(RuntimeError):
            await b.call(_boom)  # probe fails
        self.assertEqual(b.state, "open")  # reopened with fresh backoff


if __name__ == "__main__":
    unittest.main()
