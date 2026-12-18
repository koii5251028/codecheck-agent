"""解析 PDF，并把条文写进数据库。"""
from codecheck_agent.db import get_conn
from codecheck_agent.ingest import parse_appendix, parse_clauses, save_clauses

clauses = parse_clauses("data/raw/gb50016.pdf") + parse_appendix("data/raw/gb50016.pdf")
with get_conn() as conn:
    save_clauses(conn, clauses)
print(f"已写入 {len(clauses)} 条")