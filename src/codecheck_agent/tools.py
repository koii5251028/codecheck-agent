"""Agent 可以使用的工具：函数本身 + 给模型看的说明书（JSON Schema）。"""
import json
from codecheck_agent.db import get_conn
from codecheck_agent.search import KeywordIndex, hybrid_search
import math
import re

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
    """混合检索，返回最相关的 k 条摘要。含表格的条文会加上提示。"""
    results = _fetch(hybrid_search(get_index(), query, k))
    with_tables = _ids_with_tables([r["clause_id"] for r in results])
    for r in results:
        r["text"] = r["text"][:300]  # 只给摘要，节省 token；需要全文时模型会调用 get_clause
        if r["clause_id"] in with_tables:
            r["有表格"] = TABLE_HINT
    return results


SEE_ALSO_RE = re.compile(r"见(?:本规范)?第\s*(\d+\.\d+\.\d+[A-Z]?)\s*条")  # 「见第3.7.1 条」「参见本规范第5.5.23条」
NOTE_MAX_CHARS = 1500  # 说明太长时截断，节省 token
NOTE_WARNING = "条文说明不是规范正文，只用于理解条文的意图和背景，不能当作规范要求；引用时写成【编号 条文说明】。"
TABLE_NOTE = "以下表格由视觉模型从规范原图转写，比正文中 OCR 识别出的表格文字更可靠；两者不一致时，以这里为准。"
TABLE_HINT = "该条含表格，摘要里的表格文字可能残缺，需要表中数值时请用 get_clause 查看"


def _fetch_tables(clause_id: str) -> list[str]:
    """取某一条的所有表格（Markdown），按表号排序。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT markdown FROM clause_tables WHERE clause_id = %s ORDER BY table_id", (clause_id,)
        ).fetchall()
    return [row[0] for row in rows]


def _ids_with_tables(ids: list[str]) -> set[str]:
    """这些条文里，哪些含有表格。"""
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT DISTINCT clause_id FROM clause_tables WHERE clause_id = ANY(%s)", (ids,)
        ).fetchall()
    return {row[0] for row in rows}


def _fetch_note(clause_id: str) -> dict | None:
    """取某一条的条文说明，没有就返回 None。"""
    with get_conn() as conn:
        row = conn.execute(
            "SELECT text, is_mandatory FROM clause_notes WHERE clause_id = %s", (clause_id,)
        ).fetchone()
    if row is None:
        return None
    text, is_mandatory = row
    if len(text) > NOTE_MAX_CHARS:
        text = text[:NOTE_MAX_CHARS] + "……（说明较长，已截断）"
    return {"text": text, "is_mandatory": is_mandatory}


def get_clause(clause_id: str) -> dict:
    """按编号取条文全文；有表格、有条文说明的，一并附上。"""
    found = _fetch([clause_id])
    if not found:
        return {"error": f"未找到条文 {clause_id}"}
    result = found[0]

    tables = _fetch_tables(clause_id)
    if tables:
        result["表格"] = {"说明": TABLE_NOTE, "内容": tables}

    note = _fetch_note(clause_id)
    if note is None:
        return result
    if note["is_mandatory"]:
        result["强制性条文"] = True

    explanation = {"注意": NOTE_WARNING, "内容": note["text"]}
    m = SEE_ALSO_RE.search(note["text"])
    if m and len(note["text"]) < 100:  # 只有一句「见第 x 条」的说明，把被参见的说明也带上
        ref = _fetch_note(m.group(1))
        if ref:
            explanation["参见说明"] = {"编号": m.group(1), "内容": ref["text"]}
    result["条文说明"] = explanation
    return result


def ceil2(x: float) -> float:
    """向上保留两位小数。先 round 一下，消除浮点误差（例如 7.800000000000001）。"""
    return math.ceil(round(x * 100, 6)) / 100


# 表 5.5.21-1：每 100 人的最小疏散净宽度（m），按楼层位置和耐火等级
EGRESS_WIDTH_PER_100 = {
    "地上1-2层": {"一、二级": 0.65, "三级": 0.75, "四级": 1.00},
    "地上3层": {"一、二级": 0.75, "三级": 1.00},
    "地上4层及以上": {"一、二级": 1.00, "三级": 1.25},
    "地下(与地面高差≤10m)": {"一、二级": 0.75},
    "地下(与地面高差>10m)": {"一、二级": 1.00},
}


def calc_egress_width(
    floor_position: str,
    fire_rating: str = "一、二级",
    people: int | None = None,
    area: float | None = None,
    density: float | None = None,
) -> dict:
    """按 5.5.21 计算某层疏散楼梯、走道、门所需的总净宽度。"""
    row = EGRESS_WIDTH_PER_100.get(floor_position)
    if row is None:
        return {"error": f"floor_position 只能是：{list(EGRESS_WIDTH_PER_100)}"}
    per100 = row.get(fire_rating)
    if per100 is None:
        return {"error": f"{floor_position} 在表 5.5.21-1 中没有「{fire_rating}」耐火等级的取值"}
    if people is None:
        if area is None or density is None:
            return {"error": "需要提供 people，或者同时提供 area 和 density"}
        people = math.ceil(round(area * density, 6))  # 人数向上取整，偏安全
    total = ceil2(people / 100 * per100)
    return {
        "clause_id": "5.5.21",
        "疏散人数": people,
        "每100人最小净宽度_m": per100,
        "所需总净宽度_m": total,
        "计算过程": f"{people} 人 ÷ 100 × {per100} m = {total} m",
        "提示": "单部疏散楼梯的净宽还不应小于 1.10m，高层公共建筑不应小于 1.20m（见 5.5.18）",
    }


# 表 5.3.1：民用建筑防火分区的最大允许建筑面积（m²）
COMPARTMENT_MAX_AREA = {
    ("高层", "一、二级"): 1500,
    ("单多层", "一、二级"): 2500,
    ("单多层", "三级"): 1200,
    ("单多层", "四级"): 600,
    ("地下或半地下", "一级"): 500,
    ("地下或半地下设备用房", "一级"): 1000,  # 表 5.3.1 备注：设备用房不应大于 1000m²
}


def check_compartment_area(
    building_type: str, fire_rating: str, has_sprinkler: bool, area: float | None = None
) -> dict:
    """按表 5.3.1 查防火分区的最大允许建筑面积，并判断拟设面积是否满足。"""
    base = COMPARTMENT_MAX_AREA.get((building_type, fire_rating))
    if base is None:
        return {"error": f"不支持的组合，可选：{[f'{b}+{r}' for b, r in COMPARTMENT_MAX_AREA]}"}
    limit = base * 2 if has_sprinkler else base  # 设置自动灭火系统时，可增加 1.0 倍
    result = {
        "clause_id": "5.3.1",
        "基本限值_m2": base,
        "设置自动灭火系统": has_sprinkler,
        "最大允许建筑面积_m2": limit,
        "提示": "商店营业厅、展览厅等另有放宽规定（见 5.3.4）；局部设置自动灭火系统时，只能按局部面积增加",
    }
    if building_type == "地下或半地下":
        result["提示"] += "；地下设备用房（水、暖、电等保障用房）另有规定，基本限值 1000㎡，请选「地下或半地下设备用房」"
    if area is not None:
        result["拟设面积_m2"] = area
        result["是否满足"] = area <= limit
    return result

# 给模型看的「说明书」。模型就是靠 description 来判断什么时候该用哪个工具，所以要写清楚
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "search_clauses",
            "description": "按条文编号获取条文全文。如果该条有条文说明（解释规定的原因、背景和意图），或属于强制性条文，也会一并返回。当检索结果的摘要不完整（例如涉及表格或多款内容），或者问题问到「为什么这样规定」、条文的意图时使用。地下或半地下的设备用房（水、暖、电等保障用房），building_type 选「地下或半地下设备用房」。",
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
        {
        "type": "function",
        "function": {
            "name": "calc_egress_width",
            "description": "按 5.5.21 计算公共建筑（剧场、电影院、礼堂、体育馆除外）某一层疏散楼梯、走道、门所需的总净宽度。可以直接给疏散人数，也可以给建筑面积和人员密度（人/㎡；商店的人员密度见表 5.5.21-2，需要先检索）。凡是涉及宽度的计算，都必须用这个工具，不要自己心算。",
            "parameters": {
                "type": "object",
                "properties": {
                    "floor_position": {"type": "string", "enum": list(EGRESS_WIDTH_PER_100), "description": "楼层位置"},
                    "fire_rating": {"type": "string", "enum": ["一、二级", "三级", "四级"], "description": "耐火等级，默认一、二级"},
                    "people": {"type": "integer", "description": "疏散人数；如果不知道，就给 area 和 density"},
                    "area": {"type": "number", "description": "该层的建筑面积（㎡）"},
                    "density": {"type": "number", "description": "人员密度（人/㎡）"},
                },
                "required": ["floor_position"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_compartment_area",
            "description": "按表 5.3.1 查询民用建筑防火分区的最大允许建筑面积，并可以判断拟设面积是否满足。设置自动灭火系统时，限值增加 1.0 倍。注意：商店营业厅、展览厅等特殊场所另见 5.3.4，需要另行检索。",
            "parameters": {
                "type": "object",
                "properties": {
                    "building_type": {"type": "string", "enum": ["高层", "单多层", "地下或半地下", "地下或半地下设备用房"]},
                    "fire_rating": {"type": "string", "enum": ["一、二级", "三级", "四级", "一级"]},
                    "has_sprinkler": {"type": "boolean", "description": "是否全部设置了自动灭火系统"},
                    "area": {"type": "number", "description": "拟设的防火分区面积（㎡），可选"},
                },
                "required": ["building_type", "fire_rating", "has_sprinkler"],
            },
        },
    },
]

TOOL_FUNCS = {
    "search_clauses": search_clauses,
    "get_clause": get_clause,
    "calc_egress_width": calc_egress_width,
    "check_compartment_area": check_compartment_area,
}


def run_tool(name: str, arguments: str) -> str:
    """执行模型请求的工具，把结果转成 JSON 字符串交回给模型。"""
    try:
        args = json.loads(arguments or "{}")
        result = TOOL_FUNCS[name](**args)
    except Exception as e:  # 工具出错时，把错误告诉模型，让它自己调整，而不是让整个程序崩掉
        result = {"error": f"{type(e).__name__}: {e}"}
    return json.dumps(result, ensure_ascii=False)