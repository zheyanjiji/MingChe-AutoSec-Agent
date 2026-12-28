"""节点执行边界。业务输出和结束事件同事务保存，恢复时跳过已提交节点。"""

import hashlib
import json
import time

from backend.db import event, transaction

from .state import State


def check_owner(c, ctx):
    """过期或撤销的执行器不能提交节点。"""
    if not c.execute(
        "SELECT 1 FROM runs WHERE id=? AND worker=? AND status='running' AND stop_requested=0 AND lease>?",
        (ctx.row["id"], ctx.token, time.time()),
    ).fetchone():
        raise RuntimeError("执行权已失效")


def bind(ctx, name, action):
    """把独立业务函数适配为 LangGraph 节点，图中只传输出引用。"""

    def invoke(state: State):
        """恢复成功节点；仅纯节点的暂时性 I/O 失败允许有限重试。"""
        rid = state["run_id"]
        label = ctx.options["labels"][name]
        key = hashlib.sha256(
            json.dumps([state, ctx.config], sort_keys=True).encode()
        ).hexdigest()
        refs = {"outputs": [*state["outputs"], name]}
        ctx.pulse()
        with transaction(True) as c:
            check_owner(c, ctx)
            old = c.execute(
                "SELECT * FROM workflow_steps WHERE run_id=? AND node=?", (rid, name)
            ).fetchone()
            if old:
                if old["input_key"] != key or old["status"] != "done":
                    raise RuntimeError("无法安全复用节点")
                ctx.results[name] = json.loads(old["output"])
                return refs
            c.execute(
                "INSERT INTO workflow_steps(run_id,node,input_key,status,attempt) VALUES(?,?,?,'started',1)",
                (rid, name, key),
            )
            event(c, rid, "node.start", f"{label} · 开始")
        start = time.monotonic()
        attempts = 1 if name == "regression" else 1 + ctx.options["retries"]
        for attempt in range(1, attempts + 1):
            try:
                ctx.pulse()
                value = action(ctx)
                break
            except Exception as exc:
                retry = isinstance(exc, OSError) and attempt < attempts
                with transaction(True) as c:
                    # 停止请求由 Worker 统一落终态，异常信息只记录类型。
                    if c.execute(
                        "SELECT 1 FROM runs WHERE id=? AND worker=? AND status='running'",
                        (rid, ctx.token),
                    ).fetchone():
                        c.execute(
                            "UPDATE workflow_steps SET status=?,attempt=?,duration_ms=? WHERE run_id=? AND node=?",
                            (
                                "started" if retry else "error",
                                attempt,
                                int((time.monotonic() - start) * 1000),
                                rid,
                                name,
                            ),
                        )
                        event(
                            c,
                            rid,
                            "node.retry" if retry else "node.error",
                            f"{label} · {type(exc).__name__}",
                        )
                if not retry:
                    raise
        elapsed = int((time.monotonic() - start) * 1000)
        with transaction(True) as c:
            check_owner(c, ctx)
            c.execute(
                "UPDATE workflow_steps SET status='done',attempt=?,duration_ms=?,output=? WHERE run_id=? AND node=?",
                (attempt, elapsed, json.dumps(value), rid, name),
            )
            event(
                c, rid, "node.done", f"{label} · {value.get('reason', '完成')} · {elapsed} ms"
            )
            if name == "profile":
                event(c, rid, "profile", f"识别到 {ctx.results['inventory']['files']} 个文件")
            if name == "baseline":
                event(c, rid, "check", "基线核对完成")
        ctx.results[name] = value
        return refs

    return invoke


def resumable(c, row):
    """只恢复节点之间的中断。未确定是否完成的外部操作不重放。"""
    options = json.loads(row["config"] or "{}").get("workflow", {})
    steps = c.execute(
        "SELECT status FROM workflow_steps WHERE run_id=?", (row["id"],)
    ).fetchall()
    return bool(
        steps
        and not row["stop_requested"]
        and row["resumes"] < options.get("resume_limit", 0)
        and all(s[0] == "done" for s in steps)
    )
