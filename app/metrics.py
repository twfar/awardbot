"""Lightweight server load sampling (CPU and RAM) for the home dashboard.

Uses only the standard library: system CPU counters on Windows and Linux,
process CPU as a portable fallback, and available memory counters where the
platform exposes them. Samples live in memory for the current server run.
"""
import ctypes
import os
import threading
import time
from collections import deque

INTERVAL = 5            # seconds between samples
HISTORY = 720           # one hour of samples at INTERVAL seconds


def _read_cpu():
    """Return (busy, total) CPU counters or None when the platform has none."""
    if os.name == 'nt':
        class FILETIME(ctypes.Structure):
            _fields_ = [('low', ctypes.c_uint32), ('high', ctypes.c_uint32)]

        idle, kernel, user = FILETIME(), FILETIME(), FILETIME()
        try:
            ok = ctypes.windll.kernel32.GetSystemTimes(
                ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user))
        except (AttributeError, OSError):
            return None
        if not ok:
            return None
        value = lambda part: (part.high << 32) | part.low  # noqa: E731
        total = value(kernel) + value(user)  # kernel time includes idle time
        return total - value(idle), total
    try:
        with open('/proc/stat', encoding='ascii') as stream:
            parts = stream.readline().split()
        if not parts or parts[0] != 'cpu':
            return None
        numbers = [int(part) for part in parts[1:]]
        idle = numbers[3] + (numbers[4] if len(numbers) > 4 else 0)
        return sum(numbers) - idle, sum(numbers)
    except (OSError, ValueError, IndexError):
        return None


def _process_cpu():
    previous = (time.process_time(), time.monotonic())
    cores = os.cpu_count() or 1

    def percent():
        nonlocal previous
        now = (time.process_time(), time.monotonic())
        used, elapsed = now[0] - previous[0], now[1] - previous[1]
        previous = now
        if elapsed <= 0:
            return 0.0
        return max(0.0, min(100.0, 100.0 * used / (elapsed * cores)))

    return percent


def cpu_sampler():
    """Create a callable returning CPU load in percent (0–100)."""
    previous = _read_cpu()
    if previous is None:
        return _process_cpu()

    def percent():
        nonlocal previous
        current = _read_cpu()
        if current is None:
            return 0.0
        busy, total = current[0] - previous[0], current[1] - previous[1]
        previous = current
        if total <= 0:
            return 0.0
        return max(0.0, min(100.0, 100.0 * busy / total))

    return percent


def memory_percent():
    """Return used RAM in percent or None when it cannot be measured."""
    if os.name == 'nt':
        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ('dwLength', ctypes.c_uint32), ('dwMemoryLoad', ctypes.c_uint32),
                ('ullTotalPhys', ctypes.c_uint64), ('ullAvailPhys', ctypes.c_uint64),
                ('ullTotalPageFile', ctypes.c_uint64), ('ullAvailPageFile', ctypes.c_uint64),
                ('ullTotalVirtual', ctypes.c_uint64), ('ullAvailVirtual', ctypes.c_uint64),
                ('ullAvailExtendedVirtual', ctypes.c_uint64),
            ]

        status = MEMORYSTATUSEX()
        status.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        try:
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return max(0.0, min(100.0, float(status.dwMemoryLoad)))
        except (AttributeError, OSError):
            pass
        return None
    try:
        info = {}
        with open('/proc/meminfo', encoding='ascii') as stream:
            for line in stream:
                key, _, rest = line.partition(':')
                if key in ('MemTotal', 'MemAvailable', 'MemFree'):
                    info[key] = int(rest.split()[0])
        total = info.get('MemTotal')
        available = info.get('MemAvailable', info.get('MemFree'))
        if total and available is not None:
            return max(0.0, min(100.0, 100.0 * (total - available) / total))
    except (OSError, ValueError):
        pass
    return None


class Monitor:
    """Background sampler keeping the most recent load points in memory."""

    def __init__(self, sampler=None, memory=None, interval=INTERVAL,
                 history=HISTORY, clock=time.time):
        self.interval = interval
        self.history = history
        self._clock = clock
        self._sampler = sampler or cpu_sampler()
        self._memory = memory or memory_percent
        self._samples = deque(maxlen=history)
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    def sample(self, now=None):
        timestamp = self._clock() if now is None else now
        try:
            cpu = self._sampler()
        except Exception:
            cpu = 0.0
        try:
            ram = self._memory()
        except Exception:
            ram = None
        point = {
            't': int(timestamp),
            'cpu': round(max(0.0, min(100.0, float(cpu or 0.0))), 1),
            'ram': None if ram is None else round(max(0.0, min(100.0, float(ram))), 1),
        }
        with self._lock:
            self._samples.append(point)
        return point

    def _run(self):
        while True:
            self.sample()
            if self._stop.wait(self.interval):
                return

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name='server-load', daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def snapshot(self):
        with self._lock:
            return list(self._samples)


monitor = Monitor()
