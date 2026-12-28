"""单进程执行器，固定回归与普通工程隔离。"""

import json
import subprocess
import threading
import zipfile
import zlib
from contextlib import closing

from backend.db import db, update

from .demo import IMAGE, regression
from .inventory import inspect_zip

slot = threading.Lock()


def process(rid, data, mode, seconds):
    """串行检查清单，业务未通过与程序异常分别记录。"""
    demo = mode in ("v1", "v2")
    with slot, closing(db()) as c:
        try:
            with c:
                update(c, rid, "inventory", "正在读取工程清单")
            summary = inspect_zip(data)
            summary["timeout"] = seconds if demo else None
            summary["source"] = mode
            with c:
                c.execute("UPDATE runs SET summary=? WHERE id=?", (json.dumps(summary), rid))
                update(c, rid, "profile", f"识别到 {summary['files']} 个文件")
                update(
                    c,
                    rid,
                    "check",
                    f"固定回归 · {IMAGE}" if demo else "依赖基线检查，未执行上传代码",
                )
            checks = regression(data, seconds) if demo else None
            with c:
                c.execute("UPDATE runs SET checks=? WHERE id=?", (json.dumps(checks), rid))
                update(c, rid, "report", "报告数据已冻结", "completed")
        except (
            ValueError,
            zipfile.BadZipFile,
            EOFError,
            zlib.error,
            NotImplementedError,
        ) as exc:
            message = str(exc) if type(exc) is ValueError else "ZIP 或结果格式无效"
            with c:
                update(c, rid, "failed", message, "failed")
        except (OSError, subprocess.SubprocessError):
            with c:
                update(
                    c,
                    rid,
                    "failed",
                    "执行失败，请检查 Docker 服务、本地镜像及权限",
                    "failed",
                )
        except Exception:
            with c:
                update(c, rid, "failed", "任务异常，未生成完整报告", "failed")
            raise
