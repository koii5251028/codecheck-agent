"""端到端评测：让 Agent 回答评测题，再从多个角度打分，结果保存到 eval/results/。

用法：
  uv run python scripts/eval_e2e.py --split dev --label baseline   # 20 题开发集
  uv run python scripts/eval_e2e.py --split all --label baseline   # 全部 50 题
"""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from codecheck_agent.agent import BRACKET_RE, CLAUSE_ID_RE, retrieved_ids, run_agent
from codecheck_agent.llm import LLM_MODEL, get_client

DEV_IDS = {
    "q001", "q002", "q003", "q004", "q005", "q009", "q014", "q017", "q018", "q019",
    "q022", "q023", "q026", "q027", "q030", "q036", "q040", "q042", "q045", "q049",
}

# 裁判 1：正确性。对照标准答案，看答得对不对
CORRECTNESS_PROMPT = """你是建筑防火规范评审专家。请对照标准答案，给「待评回答」打分。

评分标准：
2 分：核心结论正确，关键数值、适用条件和规范用词（应/不应/宜/不宜/严禁）都正确，没有遗漏重要的子问题。
1 分：主要结论正确，但遗漏了重要的子问题或条件，或者有次要的数值、用词错误。
0 分：核心结论错误、关键数值错误，或者没有给出实质性的回答。
注意：措辞不同但意思相同，不扣分；回答比标准答案多出的正确内容，不扣分。

【问题】{question}
【标准答案】{standard}
【待评回答】{answer}

只输出 JSON，格式为：{{"score": 0 或 1 或 2, "reason": "一句话说明理由"}}"""

# 裁判 2：忠实度。只看 Agent 实际检索到的原文，检查回答有没有依据
# 裁判 2：忠实度。只看 Agent 实际检索到的原文，检查回答有没有依据
FAITHFULNESS_PROMPT = """你是严格的事实核查员。下面是用户的问题、Agent 检索到的规范原文（证据），以及 Agent 的回答。
请逐一检查回答中的每一个规范性陈述（数值、限值、适用条件、结论），能否在证据中找到依据。
重要：只看证据，不要使用你自己掌握的任何规范知识。即使某个陈述本身是正确的，只要证据里没有，就算没有依据。

以下情况不算没有依据：
- 复述问题中给出的已知条件（例如建筑类型、高度、层数、面积、耐火等级、是否设置自动灭火系统），这些条件视为事实；
- 明确说明「未在检索到的条文中找到」的内容。
但是，根据已知条件推出的规范性结论（适用哪条规定、限值是多少、是否满足），仍然必须在证据中有依据。

评分标准：
2 分：所有规范性陈述都能在证据中找到依据。
1 分：主要结论有依据，但有个别次要陈述在证据中找不到。
0 分：关键结论或关键数值在证据中找不到依据。

【问题】
{question}

【证据】
{evidence}

【回答】
{answer}

只输出 JSON，格式为：{{"score": 0 或 1 或 2, "unsupported": ["证据中找不到依据的陈述，最多列 3 条"]}}"""


def ask_judge(prompt: str) -> dict:
    """调用大模型当裁判，返回解析后的 JSON。"""
    resp = get_client().chat.completions.create(
        model=LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0,
        response_format={"type": "json_object"},
        extra_body={"thinking": {"type": "disabled"}},
    )
    text = resp.choices[0].message.content or ""
    try:
        data = json.loads(text)
        data["score"] = int(data["score"])
        return data
    except (json.JSONDecodeError, KeyError, ValueError):
        return {"score": 0, "reason": f"裁判的输出无法解析：{text[:100]}"}


def collect_evidence(steps: list[dict]) -> str:
    """把这次检索到的所有条文原文（以及计算工具的结果）拼成证据。同一条有多份时，取最长的那份。"""
    texts: dict[str, str] = {}
    for s in steps:
        data = json.loads(s["result"])
        items = data if isinstance(data, list) else [data]
        for item in items:
            if isinstance(item, dict) and "clause_id" in item:
                text = item.get("text") or json.dumps(item, ensure_ascii=False)  # 计算工具没有 text，就用整个结果
                if item.get("强制性条文"):
                    text = "（本条为强制性条文）" + text
                tables = item.get("表格")
                if tables:  # get_clause 带回的表格也算证据
                    text += "\n" + "\n\n".join(tables["内容"])
                note = item.get("条文说明")
                if note:  # get_clause 带回的条文说明也算证据
                    text += f"\n【{item['clause_id']} 条文说明】{note['内容']}"
                    ref = note.get("参见说明")
                    if ref:
                        text += f"\n【{ref['编号']} 条文说明】{ref['内容']}"
                is_calc = "text" not in item  # 计算工具的结果没有 text 字段
                key = f"{item['clause_id']} 计算工具结果" if is_calc else item["clause_id"]
                if len(text) > len(texts.get(key, "")):
                    texts[key] = text
    return "\n\n".join(f"【{cid}】{t}" for cid, t in texts.items()) or "（没有检索到任何内容）"


def evaluate_one(item: dict) -> dict:
    """评测一道题。单道题出错时返回一行错误记录，不拖垮整次评测；余额不足时直接停止。"""
    try:
        return _evaluate_one(item)
    except Exception as e:
        if getattr(e, "status_code", None) == 402:  # 余额不足：后面的题一定都会失败，没必要继续
            raise
        return {"id": item["id"], "type": item["type"], "note": item.get("note"),
                "score": 0, "faithfulness": 0, "judge_reason": f"运行出错：{type(e).__name__}: {e}", "error": True}


def _evaluate_one(item: dict) -> dict:
    """评测一道题的具体步骤：运行 Agent，再请两个裁判打分。"""
    result = run_agent(item["question"])
    answer = result["answer"] or ""
    expected = set(item["expected"])
    got = retrieved_ids(result["steps"])
    cited = {cid for inside in BRACKET_RE.findall(answer) for cid in CLAUSE_ID_RE.findall(inside)}

    correctness = ask_judge(CORRECTNESS_PROMPT.format(
        question=item["question"], standard=item["standard_answer"], answer=answer))
    faithfulness = ask_judge(FAITHFULNESS_PROMPT.format(
        question=item["question"], evidence=collect_evidence(result["steps"]), answer=answer))

    return {
        "id": item["id"],
        "type": item["type"],
        "note": item.get("note"),
        "score": correctness["score"],
        "judge_reason": correctness.get("reason", ""),
        "faithfulness": faithfulness["score"],
        "unsupported": faithfulness.get("unsupported", []),
        "recall": len(expected & got) / len(expected) if expected else None,
        "citation_precision": len(cited & expected) / len(cited) if cited else None,
        "key_points_hit": sum(kp in answer for kp in item["key_points"]) / len(item["key_points"]),
        "guardrail": result["guardrail"],
        "forced_final": result.get("forced_final", False),
        "llm_calls": result["llm_calls"],
        "prompt_tokens": result["prompt_tokens"],
        "completion_tokens": result["completion_tokens"],
        "latency_ms": result["latency_ms"],
        "trace_id": result["trace_id"],
        "answer": answer,
    }


def mean(values) -> float:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else float("nan")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=["dev", "all"], default="dev")
    parser.add_argument("--label", default="run", help="这次评测的名字，比如 baseline")
    parser.add_argument("--workers", type=int, default=4, help="同时评测几道题")
    args = parser.parse_args()

    with open("eval/questions.jsonl", encoding="utf-8") as f:
        items = [json.loads(line) for line in f if line.strip()]
    if args.split == "dev":
        items = [it for it in items if it["id"] in DEV_IDS]
    print(f"开始评测 {len(items)} 题，同时运行 {args.workers} 个……")

    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        rows = list(pool.map(evaluate_one, items))
    wall = time.perf_counter() - start

    out = Path("eval/results") / f"{time.strftime('%Y%m%d-%H%M')}_{args.label}_{args.split}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    ok = [r for r in rows if not r.get("error")]
    n = len(rows)
    lat = sorted(r["latency_ms"] for r in ok) or [0]
    print(f"\n===== {args.label} / {args.split}：共 {n} 题，出错 {n - len(ok)} 题 =====")
    print(f"【正确性】平均得分   {mean([r['score'] for r in rows]):.2f} / 2")
    print(f"【正确性】完全正确率 {sum(r['score'] == 2 for r in rows) / n:.0%}")
    print(f"【忠实度】平均得分   {mean([r['faithfulness'] for r in rows]):.2f} / 2")
    print(f"【忠实度】完全有据率 {sum(r['faithfulness'] == 2 for r in rows) / n:.0%}")
    print(f"检索召回             {mean([r['recall'] for r in ok]):.0%}")
    print(f"引用准确率           {mean([r['citation_precision'] for r in ok]):.0%}")
    print(f"强制作答             {sum(bool(r.get('forced_final')) for r in ok)} 题")
    print(f"护栏通过率           {sum(r['guardrail'] == '通过' for r in ok) / max(len(ok), 1):.0%}")
    print(f"平均调用大模型       {mean([r['llm_calls'] for r in ok]):.1f} 次")
    print(f"平均输入 / 输出      {mean([r['prompt_tokens'] for r in ok]):.0f} / {mean([r['completion_tokens'] for r in ok]):.0f} tokens")
    print(f"耗时 P50 / P95       {lat[len(lat) // 2] / 1000:.1f}s / {lat[min(len(lat) - 1, int(len(lat) * 0.95))] / 1000:.1f}s")
    print(f"评测总用时           {wall:.0f}s")

    print("\n正确性没拿满分的题：")
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["score"] < 2:
            print(f"  {r['id']} 得 {r['score']} 分：{r['judge_reason'][:60]}")
    print("\n忠实度没拿满分的题（有没有依据的陈述）：")
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["faithfulness"] < 2:
            print(f"  {r['id']} 得 {r['faithfulness']} 分：{'；'.join(r.get('unsupported', []))[:80]}")
    print(f"\n详细结果已保存到 {out}")


if __name__ == "__main__":
    main()