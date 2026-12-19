"""检查条文说明的解析结果：数量、长度、编号是否都能在正文里找到。"""
from collections import Counter
from codecheck_agent.db import get_conn
from codecheck_agent.ingest import PAGE_OFFSET, group_ids, is_mandatory, parse_notes

PDF = "data/raw/gb50016.pdf"

skipped: list = []
notes = parse_notes(PDF, skipped)

print(f"条文说明共 {len(notes)} 条")
print("各章条数:", dict(sorted(Counter(n.chapter for n in notes).items())))
print("强制性条文:", sum(is_mandatory(n.text) for n in notes), "条")

by_len = sorted(notes, key=lambda n: len(n.text))
print("\n最短 5 条：")
for n in by_len[:5]:
    print(f"  {n.clause_id} (p{n.page}) {len(n.text)}字：{n.text[:60]}")
print("\n最长 5 条：")
for n in by_len[-5:]:
    print(f"  {n.clause_id} (p{n.page}) {len(n.text)}字：{n.text[:40]} …… {n.text[-40:]}")

# 和正文对照：说明的编号应该都能在正文里找到
with get_conn() as conn:
    body_ids = {row[0] for row in conn.execute("SELECT clause_id FROM clauses")}
orphans = [n.clause_id for n in notes if n.clause_id not in body_ids]
print(f"\n正文里找不到的编号（可能是识别错误）：{orphans}")
covered = {cid for n in notes for cid in group_ids(n)}
print(f"有条文说明的正文条数：{len(body_ids & covered)} / {len(body_ids)}")

groups = [group_ids(n) for n in notes if len(group_ids(n)) > 1]
print(f"\n一段说明对应多条的，共 {len(groups)} 组：")
for ids in groups:
    print(f"  {ids}")
print(f"\n可疑行（编号变大、但后面跟着文字），共 {len(skipped)} 行：")
for pno, line in skipped:
    print(f"  p{pno - PAGE_OFFSET}: {line[:60]}")

last = notes[-1]
print(f"\n最后一条：{last.clause_id} (p{last.page})，结尾：{last.text[-80:]}")