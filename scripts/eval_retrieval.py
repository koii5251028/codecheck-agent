"""用评测集给三种检索方式打分。

Recall@5：标准答案里的条文，有多少出现在了前 5 条里。越高越好。
MRR：第一个正确答案排第几名，取倒数后求平均。排第 1 得 1 分，排第 2 得 0.5 分……越高越好。
"""
import json

from codecheck_agent.search import KeywordIndex, hybrid_search, vector_search

K = 5
with open("eval/questions.jsonl", encoding="utf-8") as f:
    questions = [json.loads(line) for line in f if line.strip()]
idx = KeywordIndex()

methods = {
    "BM25": lambda q: [cid for cid, _ in idx.search(q, K)],
    "向量": lambda q: [cid for cid, _ in vector_search(q, K)],
    "混合": lambda q: hybrid_search(idx, q, K),
}

print(f"评测集共 {len(questions)} 题")
for name, retrieve in methods.items():
    recalls, rrs = [], []
    for item in questions:
        got = retrieve(item["question"])
        expected = set(item["expected"])
        recalls.append(len(expected & set(got)) / len(expected))
        rank = next((i + 1 for i, cid in enumerate(got) if cid in expected), None)
        rrs.append(1 / rank if rank else 0.0)
    n = len(questions)
    print(f"{name}\tRecall@{K} = {sum(recalls) / n:.2f}\tMRR = {sum(rrs) / n:.2f}")