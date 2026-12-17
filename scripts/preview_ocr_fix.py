"""预览 OCR 清洗规则：每条规则会改多少处，并给出修改前后的例子。不会改动数据库。

用法：
  uv run python scripts/preview_ocr_fix.py          每条规则显示前 5 个例子
  uv run python scripts/preview_ocr_fix.py 乙       只看说明里含「乙」的规则，显示全部例子
"""
import sys

from codecheck_agent.db import get_conn
from codecheck_agent.ocr_fix import RULES

keyword = sys.argv[1] if len(sys.argv) > 1 else None

with get_conn() as conn:
    rows = conn.execute("SELECT clause_id, text FROM clauses ORDER BY clause_id").fetchall()

for desc, pattern, repl in RULES:
    if keyword and keyword not in desc:
        continue
    hits = []
    for cid, text in rows:
        for m in pattern.finditer(text):
            s, e = max(0, m.start() - 8), min(len(text), m.end() + 8)
            before = text[s:e]
            after = before[: m.start() - s] + repl + before[m.end() - s :]
            hits.append((cid, before, after))
    print(f"\n【{desc}】共 {len(hits)} 处")
    for cid, before, after in hits if keyword else hits[:5]:
        print(f"  {cid}: {before!r}  →  {after!r}")