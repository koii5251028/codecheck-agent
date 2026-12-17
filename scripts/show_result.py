"""查看某次评测里某一道题的详情。
用法：uv run python scripts/show_result.py eval/results/文件名.jsonl q001"""
import json
import sys

path, qid = sys.argv[1], sys.argv[2]
with open("eval/questions.jsonl", encoding="utf-8") as f:
    questions = {q["id"]: q for q in (json.loads(line) for line in f if line.strip())}
with open(path, encoding="utf-8") as f:
    rows = [json.loads(line) for line in f if line.strip()]

for r in rows:
    if r["id"] == qid:
        q = questions[qi  d]
        print("【问题】", q["question"])
        print("\n【标准答案】", q["standard_answer"])
        print("\n【Agent 的回答】", r.get("answer", ""))
        print(f"\n【裁判】{r['score']} 分：{r['judge_reason']}")
        print(f"【检索召回】{r.get('recall')}　【trace_id】{r.get('trace_id')}")