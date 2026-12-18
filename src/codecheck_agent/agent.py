"""Agent 循环：模型决定调用哪个工具 → 程序执行 → 结果交回给模型 → 直到模型给出回答。"""
import json
import re
import time

from codecheck_agent.llm import LLM_MODEL, LLM_THINKING, get_client
from codecheck_agent.tools import TOOL_SCHEMAS, run_tool
from codecheck_agent.tracing import save_trace

SYSTEM_PROMPT = """你是建筑防火规范审查助手，依据《建筑设计防火规范》GB 50016-2014（2018年版）回答问题。
规则：
1. 回答前必须先用 search_clauses 检索。检索结果只是摘要；需要引用条文中的具体数值、条件、表格或注释时，必须先用 get_clause 查看全文，不要依据摘要或自己的记忆补全。
2. 只陈述检索到的条文原文能够支持的内容。不要补充原文中没有的解释、性质判断（例如「强制性」「推荐性」「可以论证放宽」）或设计建议。
3. 结论必须在句末用【条文编号】标注出处，例如【5.5.18】。
4. 如果回答问题需要的内容在检索结果中找不到，要明确写出「该内容未在检索到的条文中找到」，不要用记忆补上；完全找不到依据时，回答「规范中未找到依据」。
5. 涉及数值计算或面积判断时，必须调用 calc_egress_width 或 check_compartment_area，不要自己心算。
6. 回答要简洁：先给结论，再给依据。"""

MAX_STEPS = 6  # 最多循环 6 轮，防止模型陷入无限调用

BRACKET_RE = re.compile(r"【([^】]*)】")      # 找出所有【...】里的内容
CLAUSE_ID_RE = re.compile(r"(?:\d+|[A-Z])\.\d+\.\d+[A-Z]?|用词说明")

def retrieved_ids(steps: list[dict]) -> set[str]:
    """从工具的调用结果里，收集这次实际检索到的所有条文编号。"""
    ids = set()
    for s in steps:
        data = json.loads(s["result"])
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and "clause_id" in item:
                ids.add(item["clause_id"])
    return ids


def check_citations(answer: str, steps: list[dict]) -> str | None:
    """检查回答里的引用。有问题就返回问题描述，没问题就返回 None。"""
    cited = {cid for inside in BRACKET_RE.findall(answer) for cid in CLAUSE_ID_RE.findall(inside)}
    if not cited:
        if "规范中未找到依据" in answer:
            return None  # 没有任何引用、并且明确拒答，才放行
        return "回答没有标注任何条文出处。"
    bad = sorted(cited - retrieved_ids(steps))
    if bad:
        return f"回答引用了未检索到的条文：{'、'.join(bad)}。"
    return None


def run_agent(question: str) -> dict:
    """对外的入口：运行 Agent，统计用量和耗时，并保存调用记录。"""
    start = time.perf_counter()
    stats = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
            "cache_hit_tokens": 0, "reasoning_tokens": 0}
    result = _loop(question, stats)
    result.update(stats)  # 把统计数据合并进结果
    result["latency_ms"] = int((time.perf_counter() - start) * 1000)
    result["trace_id"] = save_trace(question, result)
    return result


def _loop(question: str, stats: dict) -> dict:
    """Agent 循环本身。运行过程中，顺便把用量累加到 stats 里。"""
    client = get_client()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    steps = []
    retried = False  # 是否已经让模型重答过一次

    for _ in range(MAX_STEPS):
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
            extra_body={"thinking": {"type": "enabled" if LLM_THINKING else "disabled"}},
        )
        # 累加用量
        stats["llm_calls"] += 1
        stats["prompt_tokens"] += resp.usage.prompt_tokens
        stats["completion_tokens"] += resp.usage.completion_tokens
        stats["cache_hit_tokens"] += getattr(resp.usage, "prompt_cache_hit_tokens", 0) or 0
        msg = resp.choices[0].message
        details = getattr(resp.usage, "completion_tokens_details", None)
        stats["reasoning_tokens"] += getattr(details, "reasoning_tokens", 0) or 0  # 思考用掉的 token
        
        if not msg.tool_calls:  # 模型准备回答了，先过护栏
            problem = check_citations(msg.content or "", steps)
            if problem is None:
                return {"answer": msg.content, "steps": steps, "guardrail": "通过"}
            if retried:
                return {"answer": f"无法给出可靠回答（{problem}）", "steps": steps, "guardrail": "拒答"}
            retried = True
            messages.append({"role": "assistant", "content": msg.content})
            messages.append({"role": "user", "content": problem + "请先检索确认，或删除这些引用后重新回答。"})
            continue

        assistant_msg = {
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        }
        # 思考模式下，模型的思考过程在 reasoning_content 里；调用工具的过程中，要把它原样传回去
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            assistant_msg["reasoning_content"] = reasoning
        messages.append(assistant_msg)
        
        for call in msg.tool_calls:
            t0 = time.perf_counter()
            result = run_tool(call.function.name, call.function.arguments)
            ms = int((time.perf_counter() - t0) * 1000)  # 这一步工具花了多少毫秒
            steps.append({"tool": call.function.name, "args": call.function.arguments, "result": result, "ms": ms})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    return {"answer": "超过最大步数，未能得出结论。", "steps": steps, "guardrail": "超步数"}