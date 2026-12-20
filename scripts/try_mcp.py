"""用 MCP 客户端调用我们的 MCP server。

用法：
- uv run python scripts/try_mcp.py        内存模式：直接连接 server 对象，不走网络
- uv run python scripts/try_mcp.py http   网络模式：连接 http://127.0.0.1:8001/mcp（要先启动 server）
"""
import asyncio
import sys
from mcp import Client
from codecheck_agent.mcp_server import mcp
import logging
logging.getLogger("httpx").setLevel(logging.WARNING)


async def main() -> None:
    target = "http://127.0.0.1:8001/mcp" if "http" in sys.argv else mcp
    async with Client(target) as client:
        listed = await client.list_tools()
        print("服务器提供的工具：")
        for t in listed.tools:
            print(f"  {t.name}：{(t.description or '').splitlines()[0]}")

        print("\n调用 check_compartment_area：")
        r = await client.call_tool("check_compartment_area", {
            "building_type": "地下或半地下设备用房", "fire_rating": "一级", "has_sprinkler": True,
        })
        print(r.structured_content or r.content)

        print("\n调用 search_clauses：")
        r = await client.call_tool("search_clauses", {"query": "裙房 定义", "k": 2})
        print(r.structured_content or r.content)


asyncio.run(main())