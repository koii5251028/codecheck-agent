"""Agent 循环：模型决定调用哪个工具 → 程序执行 → 结果交回给模型 → 直到模型给出回答。"""
from codecheck_agent.llm import LLM_MODEL, get_client
from codecheck_agent.tools import TOOL_SCHEMAS, run_tool

SYSTEM_PROMPT = """你是建筑防火规范审查助手，依据《建筑设计防火规范》GB 50016-2014（2018年版）回答问题。
规则：
1. 回答前必须先用 search_clauses 检索；摘要不完整时，用 get_clause 查看全文。
2. 结论必须基于检索到的条文，并在句末用【条文编号】标注出处，例如【5.5.18】。
3. 如果检索到的内容不足以回答，就明确说「规范中未找到依据」，不要编造。
4. 回答要简洁：先给结论，再给依据。"""

MAX_STEPS = 6  # 最多循环 6 轮，防止模型陷入无限调用


def run_agent(question: str) -> dict:
    client = get_client()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": question},
    ]
    steps = []  # 记录每一步调用了什么工具，方便查看和排错

    for _ in range(MAX_STEPS):
        resp = client.chat.completions.create(
            model=LLM_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
            extra_body={"thinking": {"type": "disabled"}},  # 先关掉思考模式：更快、更省钱。以后可以用评测对比开和关的效果
        )
        msg = resp.choices[0].message

        if not msg.tool_calls:  # 模型没有调用工具，说明它准备好回答了
            return {"answer": msg.content, "steps": steps}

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