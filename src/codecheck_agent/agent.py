"""Agent 循环：模型决定调用哪个工具 → 程序执行 → 结果交回给模型 → 直到模型给出回答。

对外提供两种用法：
- run_agent(question)：一次性返回最终结果（评测、命令行使用）
- stream_agent(question)：生成器，边运行边产出事件（流式接口使用）
"""
import json
import os
import re
import time
from collections.abc import Iterator

from codecheck_agent.llm import LLM_MODEL, LLM_THINKING, get_client
from codecheck_agent.tools import TOOL_SCHEMAS, run_tool
from codecheck_agent.tracing import save_trace

SYSTEM_PROMPT = """你是建筑防火规范审查助手，依据《建筑设计防火规范》GB 50016-2014（2018年版）回答问题。
规则：
1. 回答前必须先用 search_clauses 检索。检索结果只是摘要；需要引用条文中的具体数值、条件、表格或注释时，必须先用 get_clause 查看全文，不要依据摘要或自己的记忆补全。
2. 只陈述检索到的内容能够支持的结论。不要补充检索结果中没有的解释、性质判断或设计建议。只有 get_clause 返回「强制性条文: true」时，才可以说该条是强制性条文；没有这个标记时，不要提及该条是否为强制性条文。
3. 结论必须在句末用【条文编号】标注出处，例如【5.5.18】。
4. get_clause 返回的「条文说明」只解释规定的原因和意图，不是规范要求。问到「为什么」或条文意图时，可以依据条文说明回答，并标注【编号 条文说明】，例如【5.5.12 条文说明】；规范要求本身必须引用正文【编号】，不要把条文说明里的话当作规范要求。
5. 如果回答问题需要的内容在检索结果中找不到，要明确写出「该内容未在检索到的条文中找到」，不要用记忆补上；完全找不到依据时，回答「规范中未找到依据」。
6. 涉及数值计算或面积判断时，必须调用 calc_egress_width 或 check_compartment_area，不要自己心算。
7. 回答要简洁：先给结论，再给依据。"""

MAX_STEPS = int(os.getenv("AGENT_MAX_STEPS", "6"))  # 最多循环几轮；测试强制作答时可以临时调小
FORCE_ANSWER_PROMPT = (
    "检索次数已经用完。请不要再调用工具，根据上面已经检索到的内容直接作答；"
    "检索结果中找不到依据的部分，写明「该内容未在检索到的条文中找到」。"
)

BRACKET_RE = re.compile(r"【([^】]*)】")                              # 找出所有【...】里的内容
CLAUSE_ID_RE = re.compile(r"(?:\d+|[A-Z])\.\d+\.\d+[A-Z]?|用词说明")  # 正文、带字母、附录编号，以及「用词说明」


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
    """一次性运行 Agent，返回最终结果。内部就是把 stream_agent 产出的事件全部取完。"""
    for event in stream_agent(question):
        if event["type"] == "final":
            return event["result"]
    raise RuntimeError("Agent 没有产出最终结果")


def stream_agent(question: str) -> Iterator[dict]:
    """运行 Agent。每发生一件事就 yield 一个事件；最后 yield 一个 final 事件，里面是完整结果。"""
    start = time.perf_counter()
    stats = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0,
             "cache_hit_tokens": 0, "reasoning_tokens": 0}
    result: dict = {}
    for event in _loop(question, stats):
        if event["type"] == "done":
            result = event["result"]  # 内部的「完成」事件不往外传，统计完再一起交出去
        else:
            yield event
    result.update(stats)
    result["latency_ms"] = int((time.perf_counter() - start) * 1000)
    result["trace_id"] = save_trace(question, result)
    yield {"type": "final", "result": result}


def _loop(question: str, stats: dict) -> Iterator[dict]:
    """Agent 循环本身。运行过程中 yield 进度事件，结束时 yield 一个 done 事件。

    最后一轮禁止调用工具、强制作答（优雅降级）：
    步数用尽时，根据已经检索到的内容给出回答，而不是直接放弃。回答照样要过引用护栏。
    """
    client = get_client()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    steps = []
    retried = False  # 是否已经让模型重答过一次

    for step in range(MAX_STEPS):
        last = step == MAX_STEPS - 1  # 最后一轮
        if last:
            messages.append({"role": "user", "content": FORCE_ANSWER_PROMPT})
            yield {"type": "forced_final"}  # 告诉前端：检索次数用完，正在根据已有内容作答

        yield {"type": "thinking", "llm_call": stats["llm_calls"] + 1}  # 即将调用大模型
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="none" if last else "auto",  # 最后一轮：工具定义还在，但不许调用
            extra_body={"thinking": {"type": "enabled" if LLM_THINKING else "disabled"}},
        )
        stats["llm_calls"] += 1
        stats["prompt_tokens"] += resp.usage.prompt_tokens
        stats["completion_tokens"] += resp.usage.completion_tokens
        stats["cache_hit_tokens"] += getattr(resp.usage, "prompt_cache_hit_tokens", 0) or 0
        details = getattr(resp.usage, "completion_tokens_details", None)
        stats["reasoning_tokens"] += getattr(details, "reasoning_tokens", 0) or 0
        msg = resp.choices[0].message

        if not msg.tool_calls:  # 模型准备回答了，先过护栏
            problem = check_citations(msg.content or "", steps)
            if problem is None:
                yield {"type": "done", "result": {"answer": msg.content, "steps": steps,
                                                  "guardrail": "通过", "forced_final": last}}
                return
            if retried or last:  # 已经重答过，或者已经没有轮次可以重答了
                yield {"type": "done", "result": {"answer": f"无法给出可靠回答（{problem}）",
                                                  "steps": steps, "guardrail": "拒答", "forced_final": last}}
                return
            retried = True
            yield {"type": "guardrail_retry", "reason": problem}  # 护栏没通过，让模型重答
            messages.append({"role": "assistant", "content": msg.content})
            messages.append({"role": "user", "content": problem + "请先检索确认，或删除这些引用后重新回答。"})
            continue

        if last:  # 已经禁止调用工具，模型却仍然要调用：放弃，走到下面的「超步数」
            break

        assistant_msg = {
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        }
        reasoning = getattr(msg, "reasoning_content", None)
        if reasoning:
            assistant_msg["reasoning_content"] = reasoning
        messages.append(assistant_msg)

        for call in msg.tool_calls:
            yield {"type": "tool_call", "tool": call.function.name, "args": call.function.arguments}
            t0 = time.perf_counter()
            output = run_tool(call.function.name, call.function.arguments)
            ms = int((time.perf_counter() - t0) * 1000)
            steps.append({"tool": call.function.name, "args": call.function.arguments, "result": output, "ms": ms})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": output})
            yield {"type": "tool_result", "tool": call.function.name, "ms": ms}

    yield {"type": "done", "result": {"answer": "超过最大步数，未能得出结论。", "steps": steps,
                                      "guardrail": "超步数", "forced_final": True}}
