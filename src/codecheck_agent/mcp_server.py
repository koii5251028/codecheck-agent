"""MCP 服务器：把规范检索、计算工具和完整的 Agent，开放给任何支持 MCP 的 AI 客户端。

运行方式：
- 本地客户端（stdio）：uv run python -m codecheck_agent.mcp_server
- 网络访问（Streamable HTTP）：uv run python -m codecheck_agent.mcp_server --http
  地址为 http://127.0.0.1:8001/mcp
"""
import logging
import sys
from typing import Any, Literal
import jieba
from mcp.server import MCPServer
from codecheck_agent import tools
from codecheck_agent.agent import run_agent
import os


jieba.setLogLevel(logging.WARNING)  # 不打印 jieba 的加载日志；stdio 模式下输出通道要保持干净

mcp = MCPServer("codecheck")


@mcp.tool()
def search_clauses(query: str, k: int = 5) -> list[dict]:
    """在《建筑设计防火规范》GB 50016-2014（2018年版）中混合检索（关键词 + 向量），
    返回最相关条文的编号、页码和摘要。含表格的条文会提示用 get_clause 查看。"""
    return tools.search_clauses(query, k)


@mcp.tool()
def get_clause(clause_id: str) -> dict[str, Any]:
    """按条文编号（例如 5.5.21）获取条文全文；有表格、条文说明或强制性条文标记的，一并返回。"""
    return tools.get_clause(clause_id)


@mcp.tool()
def calc_egress_width(
    floor_position: Literal["地上1-2层", "地上3层", "地上4层及以上",
                            "地下(与地面高差≤10m)", "地下(与地面高差>10m)"],
    fire_rating: Literal["一、二级", "三级", "四级"] = "一、二级",
    people: int | None = None,
    area: float | None = None,
    density: float | None = None,
) -> dict[str, Any]:
    """按 5.5.21 计算公共建筑某一层疏散楼梯、走道、门所需的总净宽度。
    给出疏散人数 people，或者同时给出建筑面积 area（㎡）和人员密度 density（人/㎡）。"""
    return tools.calc_egress_width(floor_position, fire_rating, people, area, density)


@mcp.tool()
def check_compartment_area(
    building_type: Literal["高层", "单多层", "地下或半地下", "地下或半地下设备用房"],
    fire_rating: Literal["一、二级", "三级", "四级", "一级"],
    has_sprinkler: bool,
    area: float | None = None,
) -> dict[str, Any]:
    """按表 5.3.1 查询民用建筑防火分区的最大允许建筑面积，可判断拟设面积 area（㎡）是否满足。
    全部设置自动灭火系统时，限值增加 1.0 倍。"""
    return tools.check_compartment_area(building_type, fire_rating, has_sprinkler, area)


@mcp.tool()
def ask_fire_code(question: str) -> dict[str, Any]:
    """用完整的 Agent（检索 + 计算工具 + 引用护栏）回答建筑防火规范问题，
    返回带【条文编号】引用的回答。会调用大模型，耗时约 5～20 秒。"""
    result = run_agent(question)
    return {"answer": result["answer"], "guardrail": result["guardrail"], "trace_id": result["trace_id"]}


if __name__ == "__main__":
    if "--http" in sys.argv:
        host = os.getenv("MCP_HOST", "127.0.0.1")  # 容器里要设成 0.0.0.0，容器外才能访问
        mcp.run(transport="streamable-http", host=host, port=8001)  # 8000 已经给 API 用了
    else:
        mcp.run()  # 默认 stdio