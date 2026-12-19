import sys

from codecheck_agent.task_queue import create_task, ensure_group

# 用法：uv run python scripts/enqueue_ingest.py [pdf路径]
# 不传参数时，默认用正式的 PDF
pdf_path = sys.argv[1] if len(sys.argv) > 1 else "data/raw/gb50016.pdf"

ensure_group()
task_id = create_task("ingest", {"pdf_path": pdf_path})
print(f"已创建任务 {task_id}：{pdf_path}")