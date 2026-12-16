"""关键词检索：jieba 分词 + BM25 打分。"""
import jieba
from rank_bm25 import BM25Okapi

from codecheck_agent.db import get_conn

from codecheck_agent.embed import embed_query

PUNCT = set("，。、；：:;,.()（）《》“”\"'!！?？-—·… ")


def tokenize(text: str) -> list[str]:
    """把一段中文切成词，去掉空白和标点。"""
    return [w for w in jieba.lcut(text) if w.strip() and w not in PUNCT]


class KeywordIndex:
    """启动时把所有条文读进内存，建好 BM25 索引；之后每次搜索都直接在内存里算。"""

    def __init__(self) -> None:
        with get_conn() as conn:
            rows = conn.execute("SELECT clause_id, text FROM clauses ORDER BY clause_id").fetchall()
        self.ids = [r[0] for r in rows]
        self.texts = {r[0]: r[1] for r in rows}  # 编号 -> 正文，方便查
        self.bm25 = BM25Okapi([tokenize(r[1]) for r in rows])

    def search(self, query: str, k: int = 5) -> list[tuple[str, float]]:
        """返回最相关的 k 条：[(条文编号, 分数), ...]"""
        scores = self.bm25.get_scores(tokenize(query))
        top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [(self.ids[i], float(scores[i])) for i in top]


def vector_search(query: str, k: int = 5) -> list[tuple[str, float]]:
    """把问题转成向量，找方向最接近的 k 条。"""
    qvec = str(embed_query(query))
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT clause_id, 1 - (embedding <=> %s::vector) AS score
            FROM clauses
            WHERE embedding IS NOT NULL
            ORDER BY embedding <=> %s::vector
            LIMIT %s
            """,
            (qvec, qvec, k),
        ).fetchall()
    return [(cid, float(score)) for cid, score in rows]

def rrf_fuse(*rankings: list[str], k: int = 60) -> list[str]:
    """RRF 融合：在每一路结果里排第 r 名，就得 1/(k+r) 分，各路的分数相加后排序。"""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for r, cid in enumerate(ranking, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1 / (k + r)
    return sorted(scores, key=scores.get, reverse=True)


def hybrid_search(index: KeywordIndex, query: str, k: int = 5, pool: int = 20) -> list[str]:
    """混合检索：两路各取前 pool 条，用 RRF 融合后，取前 k 条。"""
    kw = [cid for cid, _ in index.search(query, pool)]
    vec = [cid for cid, _ in vector_search(query, pool)]
    return rrf_fuse(kw, vec)[:k]