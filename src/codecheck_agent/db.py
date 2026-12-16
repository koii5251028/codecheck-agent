"""数据库连接。"""
import os

import psycopg

# 连接串：数据库类型://用户名:密码@地址:端口/库名
# 优先读环境变量；没有设置的话，就用本地开发的默认值
DATABASE_URL = os.getenv(
    "DATABASE_URL", "postgresql://codecheck:codecheck@localhost:5432/codecheck"
)


def get_conn() -> psycopg.Connection:
    return psycopg.connect(DATABASE_URL)