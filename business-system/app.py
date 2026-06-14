"""Flask 业务管理系统入口。

包含：登录、采购、销售、售后、利润报表、用户管理。
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime
from typing import Any, Optional

from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from auth import admin_required, load_logged_in_user, login_required
from db import (
    AFTERSALES_STATUSES,
    AFTERSALES_STATUS_LABELS,
    USER_ROLES,
    USER_ROLE_LABELS,
    get_db,
    init_db,
)

# 日期格式（ISO 短日期）
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# 简单金额校验：最多 12 位整数 + 可选 2 位小数
PRICE_RE = re.compile(r"^\d{1,12}(\.\d{1,2})?$")
# 简单整数校验（数量）
INT_RE = re.compile(r"^\d{1,9}$")


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = "change-me-in-production-please"

    @app.before_request
    def _load_user() -> None:
        load_logged_in_user()

    register_routes(app)
    return app


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def _parse_date(s: str) -> Optional[date]:
    """解析 YYYY-MM-DD；解析失败返回 None。"""
    if not s or not DATE_RE.match(s):
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        return None


def _parse_int(s: str) -> Optional[int]:
    if s is None or not INT_RE.match(str(s).strip()):
        return None
    return int(s)


def _parse_price(s: str) -> Optional[float]:
    if s is None:
        return None
    s = str(s).strip()
    if not PRICE_RE.match(s):
        return None
    return float(s)


def _is_admin() -> bool:
    return g.user is not None and g.user["role"] == "admin"


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------
def register_routes(app: Flask) -> None:

    # -------------------- 登录 / 登出 --------------------
    @app.route("/login", methods=("GET", "POST"))
    def login():
        if g.user is not None:
            return redirect(url_for("dashboard"))

        error: Optional[str] = None
        if request.method == "POST":
            username = (request.form.get("username") or "").strip()
            password = request.form.get("password") or ""
            if not username or not password:
                error = "请输入账号和密码。"
            else:
                with get_db() as conn:
                    row = conn.execute(
                        "SELECT * FROM users WHERE username = ?", (username,)
                    ).fetchone()
                if row is None or not check_password_hash(row["password_hash"], password):
                    error = "账号或密码错误。"
                else:
                    session.clear()
                    session["user_id"] = row["id"]
                    nxt = request.args.get("next") or url_for("dashboard")
                    return redirect(nxt)

        return render_template("login.html", error=error)

    @app.route("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    # -------------------- 仪表盘 --------------------
    @app.route("/")
    @login_required
    def dashboard():
        today = date.today().isoformat()
        with get_db() as conn:
            stats = {
                "purchases_today": conn.execute(
                    "SELECT COALESCE(SUM(quantity*unit_price),0) AS s "
                    "FROM purchase_orders WHERE purchase_date = ?",
                    (today,),
                ).fetchone()["s"],
                "sales_today": conn.execute(
                    "SELECT COALESCE(SUM(quantity*unit_price),0) AS s "
                    "FROM sales_orders WHERE sale_date = ?",
                    (today,),
                ).fetchone()["s"],
                "aftersales_open": conn.execute(
                    "SELECT COUNT(*) AS c FROM aftersales "
                    "WHERE status IN ('pending','processing')"
                ).fetchone()["c"],
                "aftersales_closed": conn.execute(
                    "SELECT COUNT(*) AS c FROM aftersales WHERE status='closed'"
                ).fetchone()["c"],
                "users": conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"],
            }
        return render_template("dashboard.html", stats=stats, today=today)

    # -------------------- 采购订单 --------------------
    @app.route("/purchases")
    @login_required
    def purchase_list():
        date_from = request.args.get("from", "").strip()
        date_to = request.args.get("to", "").strip()
        supplier = request.args.get("supplier", "").strip()

        sql = (
            "SELECT p.*, u.username AS operator_name "
            "FROM purchase_orders p JOIN users u ON p.operator_id = u.id "
            "WHERE 1=1"
        )
        params: list[Any] = []
        if date_from and _parse_date(date_from):
            sql += " AND p.purchase_date >= ?"
            params.append(date_from)
        if date_to and _parse_date(date_to):
            sql += " AND p.purchase_date <= ?"
            params.append(date_to)
        if supplier:
            sql += " AND p.supplier LIKE ?"
            params.append(f"%{supplier}%")
        sql += " ORDER BY p.purchase_date DESC, p.id DESC"

        with get_db() as conn:
            rows = conn.execute(sql, params).fetchall()
            suppliers = [
                r["supplier"]
                for r in conn.execute(
                    "SELECT DISTINCT supplier FROM purchase_orders "
                    "ORDER BY supplier"
                ).fetchall()
            ]
        total = sum((r["quantity"] * r["unit_price"]) for r in rows)
        return render_template(
            "purchase_list.html",
            rows=rows,
            total=total,
            suppliers=suppliers,
            filters={"from": date_from, "to": date_to, "supplier": supplier},
        )

    @app.route("/purchases/new", methods=("GET", "POST"))
    @login_required
    def purchase_new():
        return _purchase_form(None)

    @app.route("/purchases/<int:pid>/edit", methods=("GET", "POST"))
    @login_required
    def purchase_edit(pid: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM purchase_orders WHERE id = ?", (pid,)
            ).fetchone()
        if row is None:
            flash("采购单不存在。", "warning")
            return redirect(url_for("purchase_list"))
        return _purchase_form(row)

    def _purchase_form(existing: Optional[Any]):
        error: Optional[str] = None
        form = {
            "model": (existing["model"] if existing else ""),
            "quantity": (existing["quantity"] if existing else ""),
            "unit_price": (existing["unit_price"] if existing else ""),
            "supplier": (existing["supplier"] if existing else ""),
            "purchase_date": (existing["purchase_date"] if existing else date.today().isoformat()),
            "remark": (existing["remark"] if existing else ""),
        }

        if request.method == "POST":
            form["model"] = (request.form.get("model") or "").strip()
            form["quantity"] = (request.form.get("quantity") or "").strip()
            form["unit_price"] = (request.form.get("unit_price") or "").strip()
            form["supplier"] = (request.form.get("supplier") or "").strip()
            form["purchase_date"] = (request.form.get("purchase_date") or "").strip()
            form["remark"] = (request.form.get("remark") or "").strip()

            qty = _parse_int(form["quantity"])
            price = _parse_price(form["unit_price"])
            d = _parse_date(form["purchase_date"])

            if not form["model"]:
                error = "请填写型号。"
            elif not form["supplier"]:
                error = "请填写供应商。"
            elif qty is None or qty <= 0:
                error = "数量必须为正整数。"
            elif price is None or price < 0:
                error = "单价格式不正确（最多两位小数）。"
            elif d is None:
                error = "日期格式不正确（YYYY-MM-DD）。"
            else:
                with get_db() as conn:
                    if existing:
                        conn.execute(
                            "UPDATE purchase_orders SET model=?, quantity=?, "
                            "unit_price=?, supplier=?, purchase_date=?, remark=? "
                            "WHERE id=?",
                            (form["model"], qty, price, form["supplier"],
                             form["purchase_date"], form["remark"], existing["id"]),
                        )
                        flash("采购单已更新。", "success")
                    else:
                        conn.execute(
                            "INSERT INTO purchase_orders (model, quantity, "
                            "unit_price, supplier, purchase_date, operator_id, "
                            "remark) VALUES (?,?,?,?,?,?,?)",
                            (form["model"], qty, price, form["supplier"],
                             form["purchase_date"], g.user["id"], form["remark"]),
                        )
                        flash("采购单已创建。", "success")
                return redirect(url_for("purchase_list"))

        return render_template(
            "purchase_form.html",
            form=form,
            error=error,
            existing=existing,
        )

    @app.route("/purchases/<int:pid>/delete", methods=("POST",))
    @login_required
    def purchase_delete(pid: int):
        with get_db() as conn:
            conn.execute("DELETE FROM purchase_orders WHERE id = ?", (pid,))
        flash("采购单已删除。", "info")
        return redirect(url_for("purchase_list"))

    # -------------------- 销售订单 --------------------
    @app.route("/sales")
    @login_required
    def sales_list():
        date_from = request.args.get("from", "").strip()
        date_to = request.args.get("to", "").strip()
        customer = request.args.get("customer", "").strip()

        sql = (
            "SELECT s.*, u.username AS operator_name "
            "FROM sales_orders s JOIN users u ON s.operator_id = u.id "
            "WHERE 1=1"
        )
        params: list[Any] = []
        if date_from and _parse_date(date_from):
            sql += " AND s.sale_date >= ?"
            params.append(date_from)
        if date_to and _parse_date(date_to):
            sql += " AND s.sale_date <= ?"
            params.append(date_to)
        if customer:
            sql += " AND s.customer LIKE ?"
            params.append(f"%{customer}%")
        sql += " ORDER BY s.sale_date DESC, s.id DESC"

        with get_db() as conn:
            rows = conn.execute(sql, params).fetchall()
            customers = [
                r["customer"]
                for r in conn.execute(
                    "SELECT DISTINCT customer FROM sales_orders ORDER BY customer"
                ).fetchall()
            ]
        total = sum((r["quantity"] * r["unit_price"]) for r in rows)
        return render_template(
            "sales_list.html",
            rows=rows,
            total=total,
            customers=customers,
            filters={"from": date_from, "to": date_to, "customer": customer},
        )

    @app.route("/sales/new", methods=("GET", "POST"))
    @login_required
    def sales_new():
        return _sales_form(None)

    @app.route("/sales/<int:sid>/edit", methods=("GET", "POST"))
    @login_required
    def sales_edit(sid: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM sales_orders WHERE id = ?", (sid,)
            ).fetchone()
        if row is None:
            flash("销售单不存在。", "warning")
            return redirect(url_for("sales_list"))
        return _sales_form(row)

    def _sales_form(existing: Optional[Any]):
        error: Optional[str] = None
        form = {
            "model": (existing["model"] if existing else ""),
            "quantity": (existing["quantity"] if existing else ""),
            "unit_price": (existing["unit_price"] if existing else ""),
            "customer": (existing["customer"] if existing else ""),
            "sale_date": (existing["sale_date"] if existing else date.today().isoformat()),
            "remark": (existing["remark"] if existing else ""),
        }
        if request.method == "POST":
            form["model"] = (request.form.get("model") or "").strip()
            form["quantity"] = (request.form.get("quantity") or "").strip()
            form["unit_price"] = (request.form.get("unit_price") or "").strip()
            form["customer"] = (request.form.get("customer") or "").strip()
            form["sale_date"] = (request.form.get("sale_date") or "").strip()
            form["remark"] = (request.form.get("remark") or "").strip()

            qty = _parse_int(form["quantity"])
            price = _parse_price(form["unit_price"])
            d = _parse_date(form["sale_date"])

            if not form["model"]:
                error = "请填写型号。"
            elif not form["customer"]:
                error = "请填写客户。"
            elif qty is None or qty <= 0:
                error = "数量必须为正整数。"
            elif price is None or price < 0:
                error = "单价格式不正确（最多两位小数）。"
            elif d is None:
                error = "日期格式不正确（YYYY-MM-DD）。"
            else:
                with get_db() as conn:
                    if existing:
                        conn.execute(
                            "UPDATE sales_orders SET model=?, quantity=?, "
                            "unit_price=?, customer=?, sale_date=?, remark=? "
                            "WHERE id=?",
                            (form["model"], qty, price, form["customer"],
                             form["sale_date"], form["remark"], existing["id"]),
                        )
                        flash("销售单已更新。", "success")
                    else:
                        conn.execute(
                            "INSERT INTO sales_orders (model, quantity, "
                            "unit_price, customer, sale_date, operator_id, "
                            "remark) VALUES (?,?,?,?,?,?,?)",
                            (form["model"], qty, price, form["customer"],
                             form["sale_date"], g.user["id"], form["remark"]),
                        )
                        flash("销售单已创建。", "success")
                return redirect(url_for("sales_list"))

        return render_template(
            "sales_form.html",
            form=form,
            error=error,
            existing=existing,
        )

    @app.route("/sales/<int:sid>/delete", methods=("POST",))
    @login_required
    def sales_delete(sid: int):
        with get_db() as conn:
            conn.execute("DELETE FROM sales_orders WHERE id = ?", (sid,))
        flash("销售单已删除。", "info")
        return redirect(url_for("sales_list"))

    # -------------------- 售后登记 --------------------
    @app.route("/aftersales")
    @login_required
    def aftersales_list():
        status = request.args.get("status", "").strip()
        sql = (
            "SELECT a.*, u.username AS handler_name "
            "FROM aftersales a LEFT JOIN users u ON a.handler_id = u.id WHERE 1=1"
        )
        params: list[Any] = []
        if status in AFTERSALES_STATUSES:
            sql += " AND a.status = ?"
            params.append(status)
        sql += " ORDER BY a.opened_at DESC, a.id DESC"
        with get_db() as conn:
            rows = conn.execute(sql, params).fetchall()
            users = conn.execute(
                "SELECT id, username FROM users ORDER BY username"
            ).fetchall()
        return render_template(
            "aftersales_list.html",
            rows=rows,
            users=users,
            status_labels=AFTERSALES_STATUS_LABELS,
            current_status=status,
        )

    @app.route("/aftersales/new", methods=("GET", "POST"))
    @login_required
    def aftersales_new():
        return _aftersales_form(None)

    @app.route("/aftersales/<int:aid>", methods=("GET",))
    @login_required
    def aftersales_detail(aid: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT a.*, u.username AS handler_name "
                "FROM aftersales a LEFT JOIN users u ON a.handler_id = u.id "
                "WHERE a.id = ?",
                (aid,),
            ).fetchone()
        if row is None:
            flash("售后单不存在。", "warning")
            return redirect(url_for("aftersales_list"))
        users = _all_users()
        return render_template(
            "aftersales_detail.html",
            row=row,
            users=users,
            status_labels=AFTERSALES_STATUS_LABELS,
        )

    @app.route("/aftersales/<int:aid>/edit", methods=("GET", "POST"))
    @login_required
    def aftersales_edit(aid: int):
        with get_db() as conn:
            row = conn.execute(
                "SELECT * FROM aftersales WHERE id = ?", (aid,)
            ).fetchone()
        if row is None:
            flash("售后单不存在。", "warning")
            return redirect(url_for("aftersales_list"))
        return _aftersales_form(row)

    def _aftersales_form(existing: Optional[Any]):
        error: Optional[str] = None
        form = {
            "model": (existing["model"] if existing else ""),
            "customer": (existing["customer"] if existing else ""),
            "issue": (existing["issue"] if existing else ""),
            "status": (existing["status"] if existing else "pending"),
            "handler_id": (existing["handler_id"] if existing and existing["handler_id"] else ""),
            "cost": (existing["cost"] if existing else "0"),
            "opened_at": (existing["opened_at"] if existing else date.today().isoformat()),
            "closed_at": (existing["closed_at"] if existing and existing["closed_at"] else ""),
            "remark": (existing["remark"] if existing else ""),
        }
        users = _all_users()

        if request.method == "POST":
            form["model"] = (request.form.get("model") or "").strip()
            form["customer"] = (request.form.get("customer") or "").strip()
            form["issue"] = (request.form.get("issue") or "").strip()
            form["status"] = (request.form.get("status") or "pending").strip()
            form["handler_id"] = (request.form.get("handler_id") or "").strip()
            form["cost"] = (request.form.get("cost") or "0").strip()
            form["opened_at"] = (request.form.get("opened_at") or "").strip()
            form["closed_at"] = (request.form.get("closed_at") or "").strip()
            form["remark"] = (request.form.get("remark") or "").strip()

            cost = _parse_price(form["cost"]) or 0.0
            opened = _parse_date(form["opened_at"])
            closed = _parse_date(form["closed_at"]) if form["closed_at"] else None
            handler_id = _parse_int(form["handler_id"]) if form["handler_id"] else None
            status = form["status"] if form["status"] in AFTERSALES_STATUSES else "pending"

            if not form["model"]:
                error = "请填写型号。"
            elif not form["customer"]:
                error = "请填写客户。"
            elif not form["issue"]:
                error = "请填写问题描述。"
            elif opened is None:
                error = "开启日期格式不正确（YYYY-MM-DD）。"
            elif closed is not None and closed < opened:
                error = "结案日期不能早于开启日期。"
            elif cost is None or cost < 0:
                error = "成本必须为非负数。"
            else:
                # 若状态切到 closed 而没有结案日期，自动取今天
                if status == "closed" and not closed:
                    closed = date.today()
                with get_db() as conn:
                    if existing:
                        conn.execute(
                            "UPDATE aftersales SET model=?, customer=?, issue=?, "
                            "status=?, handler_id=?, cost=?, opened_at=?, "
                            "closed_at=?, remark=? WHERE id=?",
                            (form["model"], form["customer"], form["issue"],
                             status, handler_id, cost, opened.isoformat() if opened else None,
                             closed.isoformat() if closed else None,
                             form["remark"], existing["id"]),
                        )
                        flash("售后单已更新。", "success")
                    else:
                        conn.execute(
                            "INSERT INTO aftersales (model, customer, issue, "
                            "status, handler_id, cost, opened_at, closed_at, "
                            "remark) VALUES (?,?,?,?,?,?,?,?,?)",
                            (form["model"], form["customer"], form["issue"],
                             status, handler_id, cost, opened.isoformat() if opened else None,
                             closed.isoformat() if closed else None,
                             form["remark"]),
                        )
                        flash("售后单已创建。", "success")
                return redirect(url_for("aftersales_list"))

        return render_template(
            "aftersales_form.html",
            form=form,
            error=error,
            existing=existing,
            users=users,
            statuses=AFTERSALES_STATUSES,
            status_labels=AFTERSALES_STATUS_LABELS,
        )

    @app.route("/aftersales/<int:aid>/delete", methods=("POST",))
    @login_required
    def aftersales_delete(aid: int):
        with get_db() as conn:
            conn.execute("DELETE FROM aftersales WHERE id = ?", (aid,))
        flash("售后单已删除。", "info")
        return redirect(url_for("aftersales_list"))

    # -------------------- 利润报表 --------------------
    @app.route("/reports/profit")
    @login_required
    def profit_report():
        today = date.today()
        default_from = today.replace(day=1).isoformat()
        default_to = today.isoformat()

        date_from = request.args.get("from") or default_from
        date_to = request.args.get("to") or default_to
        if not _parse_date(date_from):
            date_from = default_from
        if not _parse_date(date_to):
            date_to = default_to

        with get_db() as conn:
            purchase_rows = conn.execute(
                "SELECT purchase_date AS d, "
                "       SUM(quantity*unit_price) AS amount, "
                "       COUNT(*) AS cnt "
                "FROM purchase_orders "
                "WHERE purchase_date BETWEEN ? AND ? "
                "GROUP BY purchase_date",
                (date_from, date_to),
            ).fetchall()
            sales_rows = conn.execute(
                "SELECT sale_date AS d, "
                "       SUM(quantity*unit_price) AS amount, "
                "       COUNT(*) AS cnt "
                "FROM sales_orders "
                "WHERE sale_date BETWEEN ? AND ? "
                "GROUP BY sale_date",
                (date_from, date_to),
            ).fetchall()
            aftersales_rows = conn.execute(
                "SELECT COALESCE(closed_at, opened_at) AS d, "
                "       SUM(cost) AS cost "
                "FROM aftersales "
                "WHERE status='closed' "
                "  AND COALESCE(closed_at, opened_at) BETWEEN ? AND ? "
                "GROUP BY COALESCE(closed_at, opened_at)",
                (date_from, date_to),
            ).fetchall()

        # 按日期聚合
        agg: dict[str, dict[str, float]] = {}
        for r in purchase_rows:
            agg.setdefault(r["d"], {"purchase": 0.0, "sales": 0.0, "after_cost": 0.0})
            agg[r["d"]]["purchase"] = float(r["amount"] or 0)
        for r in sales_rows:
            agg.setdefault(r["d"], {"purchase": 0.0, "sales": 0.0, "after_cost": 0.0})
            agg[r["d"]]["sales"] = float(r["amount"] or 0)
        for r in aftersales_rows:
            agg.setdefault(r["d"], {"purchase": 0.0, "sales": 0.0, "after_cost": 0.0})
            agg[r["d"]]["after_cost"] = float(r["cost"] or 0)

        rows = []
        sum_purchase = sum_sales = sum_after = 0.0
        for d in sorted(agg.keys()):
            purchase = agg[d]["purchase"]
            sales = agg[d]["sales"]
            after = agg[d]["after_cost"]
            profit = sales - purchase - after
            margin = (profit / sales * 100) if sales > 0 else 0.0
            rows.append({
                "date": d, "purchase": purchase, "sales": sales,
                "after_cost": after, "profit": profit, "margin": margin,
            })
            sum_purchase += purchase
            sum_sales += sales
            sum_after += after
        total_profit = sum_sales - sum_purchase - sum_after
        total_margin = (total_profit / sum_sales * 100) if sum_sales > 0 else 0.0

        return render_template(
            "profit_report.html",
            rows=rows,
            date_from=date_from,
            date_to=date_to,
            total={
                "purchase": sum_purchase,
                "sales": sum_sales,
                "after_cost": sum_after,
                "profit": total_profit,
                "margin": total_margin,
            },
        )

    # -------------------- 用户管理（admin） --------------------
    def _all_users() -> list[Any]:
        with get_db() as conn:
            return conn.execute(
                "SELECT id, username, role FROM users ORDER BY username"
            ).fetchall()

    @app.route("/users")
    @admin_required
    def users_list():
        with get_db() as conn:
            rows = conn.execute(
                "SELECT id, username, role, created_at FROM users ORDER BY id"
            ).fetchall()
        return render_template("users.html", rows=rows)

    @app.route("/users/new", methods=("POST",))
    @admin_required
    def users_new():
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        role = (request.form.get("role") or "user").strip()
        if not username:
            flash("账号不能为空。", "danger")
        elif not password or len(password) < 6:
            flash("密码至少 6 位。", "danger")
        elif role not in USER_ROLES:
            flash("角色不合法。", "danger")
        else:
            with get_db() as conn:
                try:
                    conn.execute(
                        "INSERT INTO users (username, password_hash, role) "
                        "VALUES (?, ?, ?)",
                        (username, generate_password_hash(password), role),
                    )
                    flash(f"已创建用户 {username}。", "success")
                except Exception as e:  # sqlite IntegrityError
                    flash(f"创建失败：{e}", "danger")
        return redirect(url_for("users_list"))

    @app.route("/users/<int:uid>/role", methods=("POST",))
    @admin_required
    def users_change_role(uid: int):
        role = (request.form.get("role") or "").strip()
        if role not in USER_ROLES:
            flash("角色不合法。", "danger")
            return redirect(url_for("users_list"))
        with get_db() as conn:
            target = conn.execute(
                "SELECT id, role FROM users WHERE id = ?", (uid,)
            ).fetchone()
            if target is None:
                flash("用户不存在。", "warning")
            elif target["role"] == "admin" and role != "admin":
                # 防止最后一个管理员被降级
                admins = conn.execute(
                    "SELECT COUNT(*) AS c FROM users WHERE role='admin'"
                ).fetchone()["c"]
                if admins <= 1:
                    flash("至少保留一名管理员。", "danger")
                    return redirect(url_for("users_list"))
            conn.execute("UPDATE users SET role=? WHERE id=?", (role, uid))
            flash("角色已更新。", "success")
        return redirect(url_for("users_list"))

    @app.route("/users/<int:uid>/password", methods=("POST",))
    @login_required
    def users_change_password(uid: int):
        # 普通用户只能改自己的；管理员可改任意
        if not _is_admin() and g.user["id"] != uid:
            return ("Forbidden", 403)
        new_pw = request.form.get("new_password") or ""
        if len(new_pw) < 6:
            flash("新密码至少 6 位。", "danger")
            return redirect(request.referrer or url_for("dashboard"))
        with get_db() as conn:
            conn.execute(
                "UPDATE users SET password_hash=? WHERE id=?",
                (generate_password_hash(new_pw), uid),
            )
            flash("密码已更新。", "success")
        # 改自己密码后强制重新登录
        if g.user["id"] == uid:
            session.clear()
            return redirect(url_for("login"))
        return redirect(url_for("users_list"))

    @app.route("/users/<int:uid>/delete", methods=("POST",))
    @admin_required
    def users_delete(uid: int):
        with get_db() as conn:
            target = conn.execute(
                "SELECT role FROM users WHERE id = ?", (uid,)
            ).fetchone()
            if target is None:
                flash("用户不存在。", "warning")
                return redirect(url_for("users_list"))
            if target["role"] == "admin":
                admins = conn.execute(
                    "SELECT COUNT(*) AS c FROM users WHERE role='admin'"
                ).fetchone()["c"]
                if admins <= 1:
                    flash("至少保留一名管理员。", "danger")
                    return redirect(url_for("users_list"))
            # 阻止删除自己（防止误操作把自己锁在外面）
            if g.user["id"] == uid:
                flash("不能删除自己。", "danger")
                return redirect(url_for("users_list"))
            conn.execute("DELETE FROM users WHERE id = ?", (uid,))
            flash("用户已删除。", "info")
        return redirect(url_for("users_list"))

    # -------------------- 错误处理 --------------------
    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="页面不存在。"), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template("error.html", code=500, message="服务器内部错误。"), 500


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
app = create_app()
init_db()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    app.run(host="0.0.0.0", port=port, debug=False)
