"""用法：uv run python scripts/ask.py "你的问题" """
import sys

from codecheck_agent.agent import run_agent

question = sys.argv[1] if len(sys.argv) > 1 else "一类高层公共建筑的疏散楼梯应该用什么形式？"
print("问题:", question)
result = run_agent(question)

for i, s in enumerate(result["steps"], 1):
    print(f"\n[第 {i} 步] 调用 {s['tool']}，参数 {s['args']}")
    print("  结果:", s["result"][:120], "...")
print("\n回答:\n" + result["answer"])
print("\n护栏:", result.get("guardrail"))
print(f"\n统计: 调用大模型 {result['llm_calls']} 次 | 输入 {result['prompt_tokens']} tokens（命中缓存 {result['cache_hit_tokens']}）| 输出 {result['completion_tokens']} tokens（其中思考 {result['reasoning_tokens']}）| 耗时 {result['latency_ms']} ms | trace_id={result['trace_id']}")