"""完整的入库流程：解析 → 清洗 → 写入数据库 → 生成向量。脚本和 Worker 共用这一个函数。"""
from codecheck_agent.db import get_conn
from codecheck_agent.embed import embed_texts
from codecheck_agent.ingest import parse_appendix, parse_clauses, save_clauses


def run_ingest(pdf_path: str) -> dict:
    clauses = parse_clauses(pdf_path) + parse_appendix(pdf_path)
    with get_conn() as conn:
        save_clauses(conn, clauses)  # 幂等：编号已存在就更新；正文变了，旧向量自动作废
        rows = conn.execute(
            "SELECT clause_id, text FROM clauses WHERE embedding IS NULL ORDER BY clause_id"
        ).fetchall()
        if rows:
            vectors = embed_texts([text for _, text in rows])
            with conn.cursor() as cur:
                cur.executemany(
                    "UPDATE clauses SET embedding = %s::vector WHERE clause_id = %s",
                    [(str(vec), cid) for (cid, _), vec in zip(rows, vectors)],
                )
            conn.commit()
    return {"clauses": len(clauses), "embedded": len(rows)}