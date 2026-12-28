"""在受信终端管理账户，密码不经过命令行参数。"""

import argparse
import getpass

from .api.auth import create_user
from .db import audit, migrate, transaction


def main():
    """首次启动交互创建管理员，其余账号显式创建或停用。"""
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "add", "disable"])
    parser.add_argument("name", nargs="?")
    parser.add_argument(
        "--role", choices=["auditor", "developer", "admin"], default="developer"
    )
    args = parser.parse_args()
    migrate()
    if args.action == "init":
        with transaction() as c:
            if c.execute("SELECT 1 FROM users WHERE role='admin' AND disabled=0").fetchone():
                return
        args.role = "admin"
    name = args.name or input("管理员用户名 / Username: ").strip()
    if args.action == "disable":
        with transaction(True) as c:
            row = c.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()
            if not row:
                raise SystemExit("用户不存在")
            c.execute("UPDATE users SET disabled=1 WHERE id=?", tuple(row))
            c.execute("DELETE FROM sessions WHERE uid=?", tuple(row))
            audit(c, None, "user.disabled", row[0])
        return
    password = getpass.getpass("Password (10-256): ")
    if password != getpass.getpass("Confirm: "):
        raise SystemExit("两次口令不一致")
    create_user(name, password, args.role)


if __name__ == "__main__":
    main()
