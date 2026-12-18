"""往队列里放一个入库任务（还没写接口之前，先用它测试 Worker）。"""
from codecheck_agent.task_queue import create_task, ensure_group

ensure_group()
task_id = create_task("ingest", {"pdf_path": "data/raw/gb50016.pdf"})
print("已创建任务", task_id)