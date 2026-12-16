"""Agent 循环：模型决定调用哪个工具 → 程序执行 → 结果交回给模型 → 直到模型给出回答。"""
from codecheck_agent.llm import LLM_MODEL, get_client
from codecheck_agent.tools import TOOL_SCHEMAS, run_tool
import json
import re
SYSTEM_PROMPT = """你是建筑防火规范审查助手，依据《建筑设计防火规范》GB 50016-2014（2018年版）回答问题。
规则：
1. 回答前必须先用 search_clauses 检索；摘要不完整时，用 get_clause 查看全文。
2. 结论必须基于检索到的条文，并在句末用【条文编号】标注出处，例如【5.5.18】。
3. 如果检索到的内容不足以回答，就明确说「规范中未找到依据」，不要编造。
4. 回答要简洁：先给结论，再给依据。
5. 涉及数值计算或面积判断时，必须调用 calc_egress_width 或 check_compartment_area，不要自己心算。
"""

MAX_STEPS = 6  # 最多循环 6 轮，防止模型陷入无限调用
BRACKET_RE = re.compile(r"【([^】]*)】")      # 找出所有【...】里的内容
CLAUSE_ID_RE = re.compile(r"\d+\.\d+\.\d+")  # 从里面提取所有 x.x.x 形式的编号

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
    if "规范中未找到依据" in answer:
        return None  # 明确拒答，是允许的
    cited = {cid for inside in BRACKET_RE.findall(answer) for cid in CLAUSE_ID_RE.findall(inside)}
    if not cited:
        return "回答没有标注任何条文出处。"
    bad = sorted(cited - retrieved_ids(steps))  # 引用了、但没检索到的编号
    if bad:
        return f"回答引用了未检索到的条文：{'、'.join(bad)}。"
    return None

def run_agent(question: str) -> dict:
    client = get_client()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    steps = []  # 记录每一步调用了什么工具，方便查看和排错
    retried = False  # 是否已经让模型重答过一次

    for _ in range(MAX_STEPS):
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
            extra_body={"thinking": {"type": "disabled"}},  # 先关掉思考模式：更快、更省钱。以后可以用评测对比开和关的效果
        )
        msg = resp.choices[0].message

        if not msg.tool_calls:  # 模型准备回答了，先过护栏
            problem = check_citations(msg.content or "", steps)
            if problem is None:
                return {"answer": msg.content, "steps": steps, "guardrail": "通过"}
            if retried:  # 已经给过一次机会，还是不行，就拒答
                return {"answer": f"无法给出可靠回答（{problem}）", "steps": steps, "guardrail": "拒答"}
            retried = True
            messages.append({"role": "assistant", "content": msg.content})
            messages.append({"role": "user", "content": problem + "请先检索确认，或删除这些引用后重新回答。"})
            continue  # 回到循环开头，让模型重新处理

        # 把模型「我要调用工具」的这条消息记进对话
        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        })
        # 执行每一个工具调用，把结果作为 tool 消息交回给模型
        for call in msg.tool_calls:
            result = run_tool(call.function.name, call.function.arguments)
            steps.append({"tool": call.function.name, "args": call.function.arguments, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})

    return {"answer": "超过最大步数，未能得出结论。", "steps": steps}