"""Gunicorn 入口。

Render / Procfile 指向的 WSGI 对象：`wsgi:app`。
"""
from app import app  # noqa: F401  (gunicorn 直接 import 此处的 app)
