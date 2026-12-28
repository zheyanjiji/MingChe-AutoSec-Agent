"""进程资源采样；CPU 百分比以单个逻辑核为 100%。"""

import threading
import time

import psutil


class Monitor:
    """按进程缓存采样，避免多客户端互相重置 CPU 时间窗。"""

    def __init__(self):
        """首次采样没有可比较的 CPU 时间。"""
        self.proc = psutil.Process()
        self.lock = threading.Lock()
        self.last = None
        self.cpu = None

    def sample(self):
        """读取常驻内存、线程数量、累计 IO 及区间 CPU。"""
        with self.lock:
            p = self.proc
            now = time.monotonic()
            cpu = p.cpu_times()
            total = cpu.user + cpu.system
            if self.last is None or now - self.last[0] >= 0.5:
                if self.last:
                    self.cpu = round(100 * (total - self.last[1]) / (now - self.last[0]), 2)
                self.last = (now, total)
            io = p.io_counters() if hasattr(p, "io_counters") else None
            return dict(
                cpu=self.cpu,
                rss=p.memory_info().rss,
                threads=p.num_threads(),
                read=io.read_bytes if io else None,
                write=io.write_bytes if io else None,
                cpu_seconds=round(total, 3),
            )


monitor = Monitor()
