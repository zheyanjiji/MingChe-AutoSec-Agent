"""本地开发同时管理 API 与独立 Worker。"""

import subprocess
import sys
import time


def main():
    """任一子进程意外退出时停止另一进程。"""
    children = []
    try:
        for args in [
            ["backend.worker"],
            ["uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", "8000"],
        ]:
            children.append(subprocess.Popen([sys.executable, "-m", *args]))
        while all(p.poll() is None for p in children):
            time.sleep(0.5)
        raise SystemExit(1)
    except KeyboardInterrupt:
        pass
    finally:
        for proc in children:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()


if __name__ == "__main__":
    main()
