"""Live numbers about this computer for the dashboard."""

from __future__ import annotations

import os
import threading
import time
from typing import Any

import psutil

# Filesystems that are not disks a person would recognise.
_VIRTUAL = {"squashfs", "tmpfs", "devtmpfs", "overlay", "proc", "sysfs", "devfs", "autofs", "ramfs", "iso9660"}

MIN_DISK = 1_000_000_000
"""Smaller partitions are firmware and recovery areas, not places people keep files."""


def _disks() -> list[dict[str, Any]]:
    disks, seen = [], set()
    for part in psutil.disk_partitions(all=False):
        if part.fstype.lower() in _VIRTUAL or part.device in seen or "/snap/" in part.mountpoint:
            continue
        if part.mountpoint.startswith(("/System/Volumes/", "/boot")) or os.path.isfile(part.mountpoint):
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:  # an empty card reader or DVD drive on Windows
            continue
        if usage.total >= MIN_DISK:
            seen.add(part.device)
            disks.append(
                {"mount": part.mountpoint, "total": usage.total, "used": usage.used, "free": usage.free,
                 "percent": usage.percent}
            )  # fmt: skip
    if not disks:  # containers may have no partitions of their own
        usage = psutil.disk_usage(os.path.abspath(os.sep))
        disks.append(
            {"mount": os.path.abspath(os.sep), "total": usage.total, "used": usage.used, "free": usage.free,
             "percent": usage.percent}
        )  # fmt: skip
    return disks


class Metrics:
    """CPU and network figures are rates, so this remembers the previous reading."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processes: dict[int, psutil.Process] = {}
        self._net = psutil.net_io_counters()
        self._net_time = time.monotonic()
        self._cpu_times = psutil.cpu_times()
        self._cpu = 0.0

    def _cpu_percent(self) -> float:
        # psutil.cpu_percent() remembers its last reading per thread and returns 0 in a new
        # one. Web requests move between threads, so compare the counters here.
        now = psutil.cpu_times()
        spent = {name: max(0.0, getattr(now, name) - getattr(self._cpu_times, name)) for name in now._fields}
        # Linux counts guest time inside user time as well.
        total = sum(v for name, v in spent.items() if not name.startswith("guest"))
        if total >= 0.1:  # less is too short to measure; repeat the last figure
            idle = spent["idle"] + spent.get("iowait", 0.0)
            self._cpu = round(100 * (total - idle) / total, 1)
            self._cpu_times = now
        return self._cpu

    def overview(self) -> dict[str, Any]:
        with self._lock:
            now, net = time.monotonic(), psutil.net_io_counters()
            elapsed = max(now - self._net_time, 0.001)
            down = up = 0.0
            if net and self._net:
                down = max(0, net.bytes_recv - self._net.bytes_recv) / elapsed
                up = max(0, net.bytes_sent - self._net.bytes_sent) / elapsed
            self._net, self._net_time = net, now
            memory = psutil.virtual_memory()
            try:
                battery = psutil.sensors_battery()
            except (AttributeError, OSError):
                battery = None
            return {
                "cpu": self._cpu_percent(),
                "cores": psutil.cpu_count(),
                "memory": {"total": memory.total, "used": memory.total - memory.available, "percent": memory.percent},
                "disks": _disks(),
                "network": {"down": down, "up": up},
                "battery": {"percent": round(battery.percent), "charging": bool(battery.power_plugged)} if battery else None,
                "uptime": int(time.time() - psutil.boot_time()),
                "processes": self._top(),
            }  # fmt: skip

    def _top(self, count: int = 12) -> list[dict[str, Any]]:
        rows, alive = [], {}
        cores = psutil.cpu_count() or 1
        for process in psutil.process_iter():
            # Reuse the object from last time: its CPU figure is the change since then.
            known = self._processes.get(process.pid)
            process = known if known is not None and known == process else process
            alive[process.pid] = process
            if process.pid == 0:  # "System Idle Process" on Windows
                continue
            try:
                with process.oneshot():
                    rows.append(
                        {"pid": process.pid, "name": process.name(), "cpu": round(process.cpu_percent() / cores, 1),
                         "memory": process.memory_info().rss}
                    )  # fmt: skip
            except (psutil.Error, OSError):
                continue
        self._processes = alive
        total = psutil.virtual_memory().total
        rows.sort(key=lambda r: r["cpu"] + 100 * r["memory"] / total, reverse=True)
        return rows[:count]
