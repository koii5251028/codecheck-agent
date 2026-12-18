"""运行切分程序，并输出统计数据，用来检查切得对不对。"""
from collections import Counter

from codecheck_agent.ingest import key, parse_appendix, parse_clauses

clauses = parse_clauses("data/raw/gb50016.pdf") + parse_appendix("data/raw/gb50016.pdf")
print("共切出条文:", len(clauses))
print("每章条数:", sorted(Counter(c.chapter for c in clauses).items()))

# 检查跳号：同一节里的条号应该是 1, 2, 3... 连续的。跳了号，说明中间有一条没识别出来
gaps = []
for a, b in zip(clauses, clauses[1:]):
    ka, kb = key(a.clause_id), key(b.clause_id)
    next_number = kb[2] == ka[2] + 1 and kb[3] == 0       # 5.4.4 -> 5.4.5，或 5.4.4B -> 5.4.5
    next_letter = kb[2] == ka[2] and kb[3] == ka[3] + 1    # 5.4.4 -> 5.4.4A -> 5.4.4B
    if ka[:2] == kb[:2] and not (next_number or next_letter):
        gaps.append(f"{a.clause_id} -> {b.clause_id}")
print(f"疑似漏掉 {len(gaps)} 处:", gaps)

print("\n前 3 条看看：")
for c in clauses[:3]:
    print(c.clause_id, c.page, c.text)
by_id = {c.clause_id: c for c in clauses}  # 做一个「编号 → 条文」的字典，方便按编号查
print("\n1.0.7 的全文：", by_id["1.0.7"].text)

print("\n最长的 5 条：")
for c in sorted(clauses, key=lambda c: len(c.text), reverse=True)[:5]:
    print(c.clause_id, len(c.text), "开头:", c.text[:40], "| 结尾:", c.text[-40:])