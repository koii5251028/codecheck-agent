"""后台 Worker：从 Redis Stream 领取任务 → 执行 → 更新状态 → 确认（ACK）。

运行：uv run python -m codecheck_agent.worker
"""
import os
import socket
import time
import psycopg
import redis

from codecheck_agent.pipeline import run_ingest
from codecheck_agent.task_queue import (GROUP, MAX_ATTEMPTS, STREAM, ensure_group,
                                        get_redis, get_task, update_task,requeue_stale)

# 每个 Worker 在消费者组里要有唯一的名字：机器名 + 进程号
CONSUMER = f"{socket.gethostname()}-{os.getpid()}"
# 一条消息被领取后，超过这么久还没被确认，就认为领取它的 Worker 出了问题，其他 Worker 可以接手
CLAIM_IDLE_MS = int(os.getenv("CLAIM_IDLE_MS", "60000"))
RECONCILE_EVERY_SEC = int(os.getenv("RECONCILE_EVERY_SEC", "60"))  # 每隔多久巡检一次
STALE_PENDING_SEC = int(os.getenv("STALE_PENDING_SEC", "300"))     # pending 多久没人动过，就算消息丢了

# 任务类型 → 处理函数
HANDLERS = {
    "ingest": lambda payload: run_ingest(payload["pdf_path"]),
}


def handle(message_id: str, task_id: int) -> None:
    r = get_redis()
    task = get_task(task_id)
    if task is None or task["status"] in ("succeeded", "failed"):
        r.xack(STREAM, GROUP, message_id)  # 已经处理完的任务（被重复投递了），直接确认，不再执行
        return

    attempts = task["attempts"] + 1
    update_task(task_id, status="running", attempts=attempts)
    print(f"[{CONSUMER}] 开始执行任务 {task_id}（第 {attempts} 次）")

    # ↓↓↓ 新加：故障注入，演练用。默认 0，不影响正常运行
    delay = float(os.getenv("FAULT_SLEEP", "0"))
    if delay:
        print(f"[{CONSUMER}] 故障注入：睡 {delay} 秒，现在可以按 Ctrl+C 杀掉我")
        time.sleep(delay)
    # ↑↑↑ 新加结束

    try:
        result = HANDLERS[task["kind"]](task["payload"])
    except Exception as e:
        error = f"{type(e).__name__}: {e}"
        if attempts >= MAX_ATTEMPTS:
            update_task(task_id, status="failed", error=error)
            r.xack(STREAM, GROUP, message_id)  # 不再重试：确认掉这条消息，任务记为失败
            print(f"[{CONSUMER}] 任务 {task_id} 失败，已达最大次数：{error}")
        else:
            update_task(task_id, status="pending", error=error)
            # 不确认：消息留在「待确认列表」里，超时后会被重新领取，也就是重试
            print(f"[{CONSUMER}] 任务 {task_id} 出错，稍后重试：{error}")
        return

    update_task(task_id, status="succeeded", result=result, error=None)
    r.xack(STREAM, GROUP, message_id)  # 执行成功后才确认
    print(f"[{CONSUMER}] 任务 {task_id} 完成：{result}")


def main() -> None:
    ensure_group()
    r = get_redis()
    print(f"Worker {CONSUMER} 已启动，等待任务……")
    last_reconcile = 0.0  # 上次巡检的时间；初始为 0，启动后马上巡检一次
    while True:
        try:
            # ⓪ 定期巡检：找回「写进了 PG、但没进 Redis」的任务
            if time.monotonic() - last_reconcile >= RECONCILE_EVERY_SEC:
                last_reconcile = time.monotonic()
                for task_id in requeue_stale(STALE_PENDING_SEC):
                    print(f"[{CONSUMER}] 巡检：任务 {task_id} 长时间 pending 且无人处理，已重新投递")
            # ① 接手「被领取了、但超时没确认」的消息（之前的 Worker 崩溃了，或者执行出错等待重试）
            claimed = r.xautoclaim(STREAM, GROUP, CONSUMER, min_idle_time=CLAIM_IDLE_MS,
                                   start_id="0-0", count=10)[1]
            # ② 读取新消息；没有新消息就最多阻塞等待 5 秒
            resp = r.xreadgroup(GROUP, CONSUMER, {STREAM: ">"}, count=1, block=5000)
        except (redis.ConnectionError, redis.TimeoutError, psycopg.OperationalError) as e:
            print(f"[{CONSUMER}] 连接出错，1 秒后重试：{e}")
            time.sleep(1)
            continue
        new = resp[0][1] if resp else []
        for message_id, fields in claimed + new:
            if not fields:  # 消息已被删除
                r.xack(STREAM, GROUP, message_id)
                continue
            handle(message_id, int(fields["task_id"]))

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Worker 已停止")