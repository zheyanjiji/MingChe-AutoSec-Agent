"""认证、权限及本机账户初始化共用逻辑。"""

import hashlib
import secrets
import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr

from backend.db import audit, transaction

router = APIRouter(prefix="/api/v1", tags=["身份"])


def password_hash(password, salt):
    """用标准库 scrypt 和每个账户独立的随机盐存储口令摘要。"""
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=1, maxmem=64 * 1024**2
    ).hex()


def create_user(name, password, role):
    """仅本机命令可创建账号，首次管理员领取历史项目。"""
    if (
        not name.strip()
        or len(name) > 64
        or len(password) < 10
        or len(password) > 256
        or role not in ("admin", "auditor", "developer")
    ):
        raise ValueError("用户名 1–64 字，口令 10–256 字，角色须有效")
    salt = secrets.token_hex(16)
    uid = str(uuid4())
    encoded = salt + ":" + password_hash(password, salt)
    with transaction(True) as c:
        c.execute(
            "INSERT INTO users(id,name,password,role) VALUES(?,?,?,?)",
            (uid, name.strip(), encoded, role),
        )
        if role != "developer":
            c.execute(
                "INSERT INTO projects(id,name,owner) VALUES(?,?,?)", (uid, "个人项目", uid)
            )
            c.execute("INSERT INTO members VALUES(?,?,'owner')", (uid, uid))
        if (
            role == "admin"
            and c.execute(
                "UPDATE projects SET owner=? WHERE id='legacy' AND owner IS NULL", (uid,)
            ).rowcount
        ):
            c.execute("INSERT INTO members VALUES('legacy',?,'owner')", (uid,))
        audit(c, uid, "user.created", uid)
    return uid


def digest(value):
    """会话原文只存在浏览器，数据库存放不可直接用于登录的摘要。"""
    return hashlib.sha256(value.encode()).hexdigest()


def current(request: Request):
    """每次检查会话、账户状态和写操作防伪令牌。"""
    raw = request.cookies.get("cm", "")
    token = digest(raw)
    with transaction() as c:
        row = c.execute(
            "SELECT u.id,u.name,u.role FROM sessions s JOIN users u ON s.uid=u.id WHERE token=? AND expires>? AND disabled=0",
            (token, time.time()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "请登录")
    csrf = digest("csrf:" + raw)
    if request.method not in ("GET", "HEAD") and not secrets.compare_digest(
        request.headers.get("x-csrf-token", "").encode(), csrf.encode()
    ):
        raise HTTPException(403, "会话校验失败，请刷新")
    return {**dict(row), "csrf": csrf}


def access(c, pid, user, write=False, owner=False):
    """未加入项目隐藏其存在性，成员按动作区分读取、写入和管理。"""
    member = c.execute(
        "SELECT role FROM members WHERE pid=? AND uid=?", (pid, user["id"])
    ).fetchone()
    if not member:
        raise HTTPException(404, "项目不存在")
    if (write and member[0] == "developer") or (owner and member[0] != "owner"):
        raise HTTPException(403, "没有操作权限")
    return member[0]


class Login(BaseModel):
    """登录请求不在对象展示中输出密码。"""

    name: str = Field(max_length=64)
    password: SecretStr = Field(max_length=256)


@router.post("/sessions")
def login(body: Login, request: Request, response: Response):
    """创建八小时本机会话，禁止普通跨站表单登录。"""
    if request.headers.get("x-workbench") != "local":
        raise HTTPException(403, "请从工作台登录")
    with transaction() as c:
        row = c.execute(
            "SELECT * FROM users WHERE name=? AND disabled=0", (body.name.strip(),)
        ).fetchone()
    salt, encoded = row["password"].split(":") if row else ("00" * 16, "")
    if not secrets.compare_digest(
        password_hash(body.password.get_secret_value(), salt), encoded
    ):
        raise HTTPException(401, "账号或密码错误")
    raw = secrets.token_urlsafe(32)
    with transaction(True) as c:
        c.execute("DELETE FROM sessions WHERE expires<=?", (time.time(),))
        c.execute(
            "INSERT INTO sessions VALUES(?,?,?)",
            (digest(raw), row["id"], int(time.time()) + 28800),
        )
        audit(c, row["id"], "login", row["id"])
    response.set_cookie(
        "cm",
        raw,
        max_age=28800,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )
    return {k: row[k] for k in ("id", "name", "role")} | {"csrf": digest("csrf:" + raw)}


@router.get("/me")
def me(request: Request):
    """恢复当前用户及防伪令牌。"""
    return current(request)


@router.delete("/sessions/current", status_code=204)
def logout(request: Request, response: Response):
    """立即注销服务器会话。"""
    user = current(request)
    with transaction(True) as c:
        c.execute("DELETE FROM sessions WHERE token=?", (digest(request.cookies["cm"]),))
        audit(c, user["id"], "logout", user["id"])
    response.delete_cookie("cm")
