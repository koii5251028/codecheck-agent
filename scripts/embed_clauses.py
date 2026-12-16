"""给还没有向量的条文生成向量，写回数据库。"""
from codecheck_agent.db import get_conn
from codecheck_agent.embed import embed_texts

with get_conn() as conn:
    rows = conn.execute(
        "SELECT clause_id, text FROM clauses WHERE embedding IS NULL ORDER BY clause_id"
    ).fetchall()
    print(f"需要生成向量: {len(rows)} 条")

    vectors = embed_texts([text for _, text in rows])
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE clauses SET embedding = %s::vector WHERE clause_id = %s",
            [(str(vec), cid) for (cid, _), vec in zip(rows, vectors)],
        )
    conn.commit()
print("完成")