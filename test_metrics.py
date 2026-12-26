import time
import unittest

from app import metrics


class MetricsTests(unittest.TestCase):
    def test_monitor_samples_clamps_values_and_keeps_history(self):
        cpu = iter([10, 50.44, 120])
        ram = iter([40.24, None, -5])
        monitor = metrics.Monitor(sampler=lambda: next(cpu), memory=lambda: next(ram),
                                  interval=0.01, history=2, clock=lambda: 1000)
        first = monitor.sample()
        second = monitor.sample(now=1005)
        third = monitor.sample(now=1010)
        self.assertEqual(first, {'t': 1000, 'cpu': 10.0, 'ram': 40.2})
        self.assertEqual(second, {'t': 1005, 'cpu': 50.4, 'ram': None})
        self.assertEqual(third, {'t': 1010, 'cpu': 100.0, 'ram': 0.0})
        self.assertEqual(monitor.snapshot(), [second, third])

    def test_monitor_survives_sampler_errors_and_runs_in_background(self):
        def broken():
            raise RuntimeError('no counters')

        monitor = metrics.Monitor(sampler=broken, memory=broken, interval=0.01, history=5)
        self.assertEqual(monitor.sample(now=7), {'t': 7, 'cpu': 0.0, 'ram': None})
        healthy = metrics.Monitor(sampler=lambda: 25, memory=lambda: 50,
                                  interval=0.01, history=5)
        healthy.start()
        healthy.start()
        self.addCleanup(healthy.stop)
        deadline = time.monotonic() + 2
        while not healthy.snapshot() and time.monotonic() < deadline:
            time.sleep(0.01)
        samples = healthy.snapshot()
        self.assertTrue(samples)
        self.assertEqual(set(samples[0]), {'t', 'cpu', 'ram'})
        self.assertEqual(samples[0]['cpu'], 25.0)
        self.assertEqual(samples[0]['ram'], 50.0)

    def test_system_samplers_return_percentages(self):
        sampler = metrics.cpu_sampler()
        for _ in range(2):
            cpu = sampler()
            self.assertIsInstance(cpu, float)
            self.assertGreaterEqual(cpu, 0.0)
            self.assertLessEqual(cpu, 100.0)
        ram = metrics.memory_percent()
        self.assertTrue(ram is None or 0.0 <= ram <= 100.0)


if __name__ == '__main__':
    unittest.main()
