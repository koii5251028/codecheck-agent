"""MCP server 的测试：用内存模式的客户端连接，不需要启动网络服务。"""
import asyncio

from mcp import Client

from codecheck_agent.mcp_server import mcp


def test_lists_all_tools():
    async def run():
        async with Client(mcp) as client:
            return {t.name for t in (await client.list_tools()).tools}

    assert asyncio.run(run()) == {
        "search_clauses", "get_clause", "calc_egress_width", "check_compartment_area", "ask_fire_code",
    }


def test_call_calc_tool():
    async def run():
        async with Client(mcp) as client:
            r = await client.call_tool("check_compartment_area", {
                "building_type": "地下或半地下设备用房", "fire_rating": "一级", "has_sprinkler": True,
            })
            return r.structured_content

    assert asyncio.run(run())["最大允许建筑面积_m2"] == 2000