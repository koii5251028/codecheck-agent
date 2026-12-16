"""对比关键词检索和向量检索。用法：uv run python scripts/try_search.py "你的问题" """
import sys

from codecheck_agent.search import KeywordIndex, vector_search

idx = KeywordIndex()
query = sys.argv[1] if len(sys.argv) > 1 else "疏散楼梯的最小净宽度"
print("问题:", query)

print("\n[关键词 BM25]")
for cid, score in idx.search(query):
    print(f"{cid:8} {score:6.2f}  {idx.texts[cid][:50]}")

print("\n[向量]")
for cid, score in vector_search(query):
    print(f"{cid:8} {score:6.3f}  {idx.texts[cid][:50]}")