"""把每次 Agent 运行的完整过程存进数据库，方便排查问题和统计成本。"""
from psycopg.types.json import Jsonb

from codecheck_agent.db import get_conn


def save_trace(question: str, result: dict) -> int:
    """保存一条调用记录，返回它的编号。"""
    with get_conn() as conn:
        row = conn.execute(
            """
            INSERT INTO traces (question, answer, guardrail, steps, llm_calls,
                                prompt_tokens, completion_tokens, cache_hit_tokens, latency_ms)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                question,
                result["answer"],
                result.get("guardrail"),
                Jsonb(result["steps"]),  # 告诉 psycopg：这是要存成 JSONB 的数据
                result["llm_calls"],
                result["prompt_tokens"],
                result["completion_tokens"],
                result["cache_hit_tokens"],
                result["latency_ms"],
            ),
        ).fetchone()
        conn.commit()
    return row[0]