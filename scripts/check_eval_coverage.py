"""检查评测集里的 expected 条文，在数据库里是否都存在。"""
import json

from codecheck_agent.db import get_conn

with open("eval/questions.jsonl", encoding="utf-8") as f:
    questions = [json.loads(line) for line in f if line.strip()]

with get_conn() as conn:
    existing = {row[0] for row in conn.execute("SELECT clause_id FROM clauses").fetchall()}

all_ids = {cid for q in questions for cid in q["expected"]}
missing: dict[str, list[str]] = {}  # 缺失的条文 -> 用到它的题目
for q in questions:
    for cid in q["expected"]:
        if cid not in existing:
            missing.setdefault(cid, []).append(q["id"])

print(f"评测集一共引用了 {len(all_ids)} 个条文，数据库里缺失 {len(missing)} 个：")
for cid, qids in sorted(missing.items()):
    print(f"  {cid:8} ← {', '.join(qids)}")