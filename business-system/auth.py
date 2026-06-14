"""鉴权模块：登录会话、装饰器、当前用户查询。"""
from __future__ import annotations

from functools import wraps
from typing import Callable, Optional

from flask import flash, g, redirect, request, session, url_for

from db import get_db


def login_required(view: Callable) -> Callable:
    """要求登录的装饰器。

    未登录用户：
      - 浏览器 GET  → 302 跳 /login
      - 浏览器 POST → 401
    """

    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if request.method == "POST":
                return ("Unauthorized", 401)
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable) -> Callable:
    """要求管理员角色的装饰器（隐含 login_required）。

    非管理员：POST 返回 403；GET 跳到 dashboard 并提示。
    """

    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "admin":
            if request.method == "POST":
                return ("Forbidden", 403)
            flash("该操作仅管理员可用。", "danger")
            return redirect(url_for("dashboard"))
        return view(*args, **kwargs)

    return wrapped


def load_logged_in_user() -> None:
    """在每个请求前从 session 中加载当前用户，挂到 g.user。"""
    user_id: Optional[int] = session.get("user_id")
    g.user = None
    if user_id is None:
        return
    with get_db() as conn:
        row = conn.execute(
            "SELECT id, username, role, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    g.user = row
