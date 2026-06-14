# 业务管理系统（Flask + SQLite）

一套自包含的、可零构建运行的 Flask 单体 Web 业务管理系统。包含登录、采购订单、销售订单、售后登记、利润报表、用户管理 6 个模块。适合个人/小微团队使用，**主打「能直接部署到 Render 免费版」**。

> 技术栈：Python 3.10+ · Flask 2.x · SQLite（标准库）· Jinja2 · Bootstrap 5（CDN）· Werkzeug 密码哈希

---

## 1. 功能一览

| 模块 | 路径 | 角色 | 关键能力 |
| --- | --- | --- | --- |
| 登录 / 登出 | `/login`、`/logout` | 全部 | 密码哈希、会话、首次启动自动建 admin 账号 |
| 仪表盘 | `/` | 全部 | 今日采购 / 销售 / 售后待办汇总卡 |
| 采购订单 | `/purchases` | 全部 | 增删改查、按日期 + 供应商筛选 |
| 销售订单 | `/sales` | 全部 | 增删改查、按日期 + 客户筛选 |
| 售后登记 | `/aftersales` | 全部 | 状态机（待处理 / 处理中 / 已完成）、详情页 |
| 利润报表 | `/reports/profit` | 全部 | 按日聚合：销售 − 采购 − 已结案售后成本、毛利率 |
| 用户管理 | `/users` | **仅 admin** | 新建 / 改角色 / 改密码 / 删除（最后一名管理员保护） |

---

## 2. 本地启动（3 步以内）

需要：Python 3.10 或更新。

```bash
# 1. 进入项目目录
cd business-system

# 2. （推荐）创建并激活虚拟环境
python -m venv venv
# Windows PowerShell
.\venv\Scripts\Activate.ps1
# macOS / Linux
# source venv/bin/activate

# 3. 安装依赖 + 启动
pip install -r requirements.txt
python app.py
# 浏览器访问 http://127.0.0.1:5000
```

> 首次启动会在当前目录自动生成 `business.db`（SQLite 文件），并打印提示：
> `[init_db] 已创建默认管理员账号：admin / admin123 （请尽快登录后修改密码！）`

### 默认账号

- 用户名：`admin`
- 密码：`admin123`

> **生产环境务必第一时间改密码**：
> 登录 → 顶栏「改密码」按钮 → 弹窗输入新密码（≥6 位）→ 自动登出 → 用新密码重新登录。
> 普通用户也可以改自己的密码；管理员可以在「用户管理」页改任意用户的密码。

---

## 3. Render 免费版部署

本项目已附 `render.yaml`（蓝图模式），点几下就能上线。

### 方式 A：直接点 Deploy to Render（最快）

1. 把本仓库推到 GitHub（详见下方「推送 GitHub」一节）。
2. 打开 README 顶部的 Deploy 链接（也可以手动进入 Render 控制台）。
3. 选仓库 → 选 `business-system` 子目录（如有 mono-repo）。
4. Render 会读取 `render.yaml`，按以下配置创建 Web Service：
   - Runtime: Python
   - Plan: Free
   - Region: Singapore（也可手动改 Oregon）
   - Build: `pip install -r requirements.txt`
   - Start: `gunicorn wsgi:app`
5. 等部署完成（一般 1–2 分钟），点开生成的 `*.onrender.com` 域名。
6. 用 `admin / admin123` 登录 → 改密码。

### 方式 B：Render 控制台手动建

1. 登录 <https://dashboard.render.com>。
2. **New +** → **Web Service**。
3. **Connect a repository**：连接你的 GitHub 账号、选仓库；若项目在子目录，`Root Directory` 填 `business-system`。
4. 配置：
   - **Runtime**: Python
   - **Build Command**: `pip install -r requirements.txt`
   - **Start Command**: `gunicorn wsgi:app`
   - **Plan**: Free
   - **Region**: Singapore（最接近中国大陆的免费区）
5. **Advanced → Environment Variables**：
   - `DATABASE` = `/tmp/business.db`（Free 实例的临时盘路径；启动会自建表）
   - `SECRET_KEY` = （点 Generate）
   - `PYTHON_VERSION` = `3.10.13`（可选；不填会按 `runtime.txt` 解析）
6. **Create Web Service**。等日志显示 `Your service is live` 即可访问。

### 推送 GitHub（前置步骤）

```bash
cd business-system
git init
git add .
git commit -m "init: business system"
git branch -M main
git remote add origin git@github.com:<your-account>/<your-repo>.git
git push -u origin main
```

---

## 4. 项目结构

```
business-system/
├── app.py             # Flask 入口 + 全部路由
├── db.py              # SQLite 初始化 + 连接管理 + Schema
├── auth.py            # 登录 / 管理员装饰器
├── wsgi.py            # gunicorn 入口
├── requirements.txt   # 依赖锁定
├── Procfile           # web: gunicorn wsgi:app
├── render.yaml        # Render 蓝图
├── .gitignore
├── README.md
└── templates/         # Jinja2 模板
    ├── base.html
    ├── login.html
    ├── dashboard.html
    ├── purchase_list.html / purchase_form.html
    ├── sales_list.html    / sales_form.html
    ├── aftersales_list.html / aftersales_form.html / aftersales_detail.html
    ├── profit_report.html
    ├── users.html
    └── error.html
```

---

## 5. 数据模型

```sql
users           (id, username UNIQUE, password_hash, role, created_at)
purchase_orders (id, model, quantity, unit_price, supplier,
                 purchase_date, operator_id, remark, created_at)
sales_orders    (id, model, quantity, unit_price, customer,
                 sale_date, operator_id, remark, created_at)
aftersales      (id, model, customer, issue, status, handler_id,
                 cost, opened_at, closed_at, remark, created_at)
```

> 销售 / 采购金额 = `quantity * unit_price`。
> 售后 `status ∈ {pending, processing, closed}`，已结案成本按 `closed_at` 计入利润报表。

---

## 6. 测试数据建议

登录后，依次录入：

1. **采购单**：`/purchases/new`
   - 型号 `A001`，数量 `10`，单价 `100`，供应商 `元器件A`，日期 `今天`，备注 `首批进货`
2. **销售单**：`/sales/new`
   - 型号 `A001`，数量 `3`，单价 `200`，客户 `客户X`，日期 `今天`，备注 `零售`
3. **售后单**：`/aftersales/new`
   - 型号 `A001`，客户 `客户X`，问题 `外壳破损`
   - 状态选 `closed`，结案日期 `今天`，成本 `30`
4. **查利润**：`/reports/profit`
   - 默认本月。
   - 当日行：销售 600 − 采购 1000 − 售后 30 = 毛利 **−430**
   - 毛利率 = −430 / 600 ≈ −71.67%
5. 回到仪表盘，验证今日采购 / 销售 / 售后卡片。

---

## 7. 已知限制 / 待办

- **数据持久化**：Render 免费实例每次重启 / 重新部署会清空磁盘（ephemeral disk），
  意味着 SQLite 数据 **随时可能丢**。两种解决方案：
  1. **付费 Postgres**：在 Render 控制台创建 Postgres，把 `DATABASE` 切到 Postgres，
     改造 `db.py` 改用 `psycopg` 即可（本项目为保持简单，**未实现**此改造）。
  2. **定时备份**：写个 cron 脚本把 `business.db` 推到 S3 / GitHub Release，再在启动时拉回。
- 没有忘记密码 / 邮箱验证（演示项目，admin 重置密码直接改库最简单）。
- 没有并发锁；多进程并发写 SQLite 走 WAL 模式更稳，部署版可加 `PRAGMA journal_mode=WAL`。
- 利润口径固定「按日」；如需按月 / 按型号维度，再加一个 GROUP BY 即可。
- 没有图表（按需求规定不画图）；如需折线图，引入 Chart.js 即可。
- 没有审计日志（谁在什么时间改了什么）；生产建议加 `audit_log` 表。

---

## 8. 开发提示

- 改 `SECRET_KEY` 一定要在生产环境通过环境变量注入；本仓库默认 secret 仅供本地。
- `DATABASE` 环境变量控制 SQLite 文件路径；不设则用相对路径 `business.db`。
- 全部写操作 POST 路由都挂了 `@login_required`；未登录请求 POST 会拿到 `401`。
- SQL 全部使用参数化占位符 `?`，不存在字符串拼接。
- 金额字段只允许最多 12 位整数 + 2 位小数；非法值会被拒绝并显示表单错误。
