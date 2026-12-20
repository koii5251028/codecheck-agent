"""任务队列：用 Redis Streams 传递任务，用 PostgreSQL 的 tasks 表记录任务状态。"""
import os

import redis
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from codecheck_agent.db import get_conn

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
STREAM = "codecheck:tasks"  # Stream 的名字
GROUP = "workers"           # 消费者组的名字：组里的多个 Worker 分摊同一个 Stream 里的消息
MAX_ATTEMPTS = 3            # 最多尝试 3 次

_redis: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _redis
    if _redis is None:
        _redis = redis.Redis.from_url(
            REDIS_URL,
            decode_responses=True,  # 返回字符串而不是字节
            socket_timeout=30,      # 客户端最多等 30 秒；必须比 xreadgroup 的 block（5 秒）长
        )
    return _redis


def ensure_group() -> None:
    """创建消费者组；已经存在就跳过。mkstream=True：Stream 不存在时顺便创建。"""
    try:
        get_redis().xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except redis.ResponseError as e:
        if "BUSYGROUP" not in str(e):  # BUSYGROUP 的意思是「这个组已经存在了」，可以忽略
            raise


def create_task(kind: str, payload: dict) -> int:
    """先在数据库里登记任务，再把任务编号放进队列。返回任务编号。"""
    with get_conn() as conn:
        task_id = conn.execute(
            "INSERT INTO tasks (kind, payload) VALUES (%s, %s) RETURNING id", (kind, Jsonb(payload))
        ).fetchone()[0]
        conn.commit()
    # 队列里只放任务编号，不放文件内容；maxlen：只保留最近约 1 万条，防止无限增长
    get_redis().xadd(STREAM, {"task_id": task_id}, maxlen=10000, approximate=True)
    return task_id


def get_task(task_id: int) -> dict | None:
    with get_conn() as conn:
        return conn.cursor(row_factory=dict_row).execute(
            "SELECT * FROM tasks WHERE id = %s", (task_id,)
        ).fetchone()


def update_task(task_id: int, **fields) -> None:
    """更新任务的若干字段，例如 update_task(1, status="running", attempts=1)。"""
    sets = ", ".join(f"{name} = %s" for name in fields)  # 字段名由我们的代码决定，不来自用户输入
    values = [Jsonb(v) if isinstance(v, dict) else v for v in fields.values()]
    with get_conn() as conn:
        conn.execute(f"UPDATE tasks SET {sets}, updated_at = now() WHERE id = %s", (*values, task_id))
        conn.commit()


def requeue_stale(max_age_sec: int) -> list[int]:
    """补偿「双写窗口」：把 pending 且很久没人动过的任务，重新投递到 Redis。

    创建任务时先写 PG、再写 Redis，两步之间如果进程崩溃或 Redis 不可用，
    任务就会停在 pending，却没有对应的消息，永远不会被处理。
    UPDATE ... RETURNING 是原子的：多个 Worker 同时巡检，同一个任务只会被其中一个领到。
    """
    with get_conn() as conn:
        rows = conn.execute(
            """UPDATE tasks SET updated_at = now()
               WHERE status = 'pending' AND updated_at < now() - %s * interval '1 second'
               RETURNING id""",
            (max_age_sec,),
        ).fetchall()
        conn.commit()
    ids = [row[0] for row in rows]
    r = get_redis()
    for task_id in ids:
        r.xadd(STREAM, {"task_id": task_id}, maxlen=10000, approximate=True)
    return ids