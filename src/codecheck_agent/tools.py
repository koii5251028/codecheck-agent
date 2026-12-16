"""Agent 可以使用的工具：函数本身 + 给模型看的说明书（JSON Schema）。"""
import json

from codecheck_agent.db import get_conn
from codecheck_agent.search import KeywordIndex, hybrid_search

_index: KeywordIndex | None = None


def get_index() -> KeywordIndex:
    """第一次用到时才建索引，之后复用。"""
    global _index
    if _index is None:
        _index = KeywordIndex()
    return _index


def _fetch(ids: list[str]) -> list[dict]:
    """按编号从数据库取条文，并保持传入的顺序。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT clause_id, page, text FROM clauses WHERE clause_id = ANY(%s)", (ids,)
        ).fetchall()
    by_id = {r[0]: {"clause_id": r[0], "page": r[1], "text": r[2]} for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def search_clauses(query: str, k: int = 5) -> list[dict]:
    """混合检索，返回最相关的 k 条摘要。"""
    results = _fetch(hybrid_search(get_index(), query, k))
    for r in results:
        r["text"] = r["text"][:300]  # 只给摘要，节省 token；需要全文时模型会调用 get_clause
    return results


def get_clause(clause_id: str) -> dict:
    """按编号取条文全文。"""
    found = _fetch([clause_id])
    return found[0] if found else {"error": f"未找到条文 {clause_id}"}


# 给模型看的「说明书」。模型就是靠 description 来判断什么时候该用哪个工具，所以要写清楚
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_clauses",
            "description": "在《建筑设计防火规范》GB 50016 中检索与问题相关的条文，返回条文编号、页码和摘要。回答任何规范问题之前都应先检索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "检索用的问题或关键词，使用规范中的专业术语效果更好"}
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_clause",
            "description": "按条文编号获取条文全文。当检索结果的摘要不完整（例如涉及表格或多款内容）时使用。",
            "parameters": {
                "type": "object",
                "properties": {"clause_id": {"type": "string", "description": "条文编号，例如 5.5.21"}},
                "required": ["clause_id"],
            },
        },
    },
]

TOOL_FUNCS = {"search_clauses": search_clauses, "get_clause": get_clause}


def run_tool(name: str, arguments: str) -> str:
    """执行模型请求的工具，把结果转成 JSON 字符串交回给模型。"""
    try:
        args = json.loads(arguments or "{}")
        result = TOOL_FUNCS[name](**args)
    except Exception as e:  # 工具出错时，把错误告诉模型，让它自己调整，而不是让整个程序崩掉
        result = {"error": f"{type(e).__name__}: {e}"}
    return json.dumps(result, ensure_ascii=False)