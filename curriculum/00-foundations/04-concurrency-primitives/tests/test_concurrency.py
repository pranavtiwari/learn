import threading
import time
import unittest

from concurrency import BoundedQueue, QueueClosedError, WorkerPool


class TestBoundedQueue(unittest.TestCase):
    def test_fifo_and_none_items(self) -> None:
        q = BoundedQueue(3)
        q.put(1)
        q.put(None)
        q.put("three")
        self.assertEqual(len(q), 3)
        self.assertEqual(q.get(), 1)
        self.assertIsNone(q.get())
        self.assertEqual(q.get(), "three")
        self.assertEqual(len(q), 0)

    def test_timeouts_on_full_and_empty(self) -> None:
        q = BoundedQueue(1)
        with self.assertRaises(TimeoutError):
            q.get(timeout=0.03)
        q.put("x")
        with self.assertRaises(TimeoutError):
            q.put("y", timeout=0.03)

    def test_backpressure_and_close_drains_remaining_items(self) -> None:
        q = BoundedQueue(2)
        q.put("a")
        q.put("b")

        put_err: list[Exception] = []

        def blocked_producer() -> None:
            try:
                q.put("c", timeout=2.0)
            except Exception as exc:
                put_err.append(exc)

        t = threading.Thread(target=blocked_producer)
        t.start()
        time.sleep(0.03)
        q.close()
        t.join(timeout=1.0)
        self.assertFalse(t.is_alive(), "blocked producer did not wake up on close()")
        self.assertEqual(len(put_err), 1)
        self.assertIsInstance(put_err[0], QueueClosedError)

        # Must drain already-queued items before raising QueueClosedError
        self.assertEqual(q.get(), "a")
        self.assertEqual(q.get(), "b")
        with self.assertRaises(QueueClosedError):
            q.get()


class TestWorkerPool(unittest.TestCase):
    def test_parallel_execution_and_futures(self) -> None:
        with WorkerPool(num_workers=4, max_queue_size=8) as pool:
            t0 = time.monotonic()
            futures = [pool.submit(lambda x: (time.sleep(0.05), x * 2)[1], i) for i in range(4)]
            results = [f.result(timeout=2.0) for f in futures]
            elapsed = time.monotonic() - t0

        self.assertEqual(results, [0, 2, 4, 6])
        self.assertLess(elapsed, 0.16, f"Expected parallel execution across 4 workers, took {elapsed:.3f}s")

    def test_exception_isolation_and_graceful_drain(self) -> None:
        completed: list[int] = []
        lock = threading.Lock()

        def boom() -> None:
            raise ValueError("kaboom")

        def work(i: int) -> int:
            time.sleep(0.01)
            with lock:
                completed.append(i)
            return i

        pool = WorkerPool(num_workers=2, max_queue_size=16)
        f_bad = pool.submit(boom)
        f_goods = [pool.submit(work, i) for i in range(6)]
        pool.shutdown(wait=True)

        with self.assertRaises(ValueError):
            f_bad.result()
        self.assertTrue(f_bad.done())
        self.assertEqual([f.result() for f in f_goods], [0, 1, 2, 3, 4, 5])
        self.assertEqual(sorted(completed), [0, 1, 2, 3, 4, 5])

        # Submitting after shutdown must fail cleanly
        with self.assertRaises(QueueClosedError):
            pool.submit(work, 99)


if __name__ == "__main__":
    unittest.main()
