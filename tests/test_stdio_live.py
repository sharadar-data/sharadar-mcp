"""Starts the server over stdio and calls it with the free sample key. Run with: pytest -m live"""

import asyncio
import os
import sys

import pytest
from mcp import StdioServerParameters
from mcp.client import Client

pytestmark = pytest.mark.live


def text_of(result):
    return "\n".join(block.text for block in result.content if hasattr(block, "text"))


def test_tools_over_stdio(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "SHARADAR_API_KEY"}
    env["SHARADAR_MCP_DIR"] = str(tmp_path)
    params = StdioServerParameters(command=sys.executable, args=["-m", "sharadar_mcp"], env=env)

    async def run():
        async with Client(params) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            assert tools == {"list_tables", "describe_table", "query_table", "save_query", "bulk_download", "get_schema"}
            assert "sharadar.com/subscribe?utm_source=mcp" in (client.instructions or "")

            listed = text_of(await client.call_tool("list_tables", {}))
            assert "fundamentals:" in listed and "free sample" in listed

            described = text_of(await client.call_tool("describe_table", {"table": "sp500"}))
            assert described.splitlines()[0].startswith("column | title")

            prices = text_of(await client.call_tool("query_table", {
                "table": "stocks", "ticker": "AAPL", "start": "2024-01-02", "end": "2024-01-05",
                "fields": "ticker,date,close", "sort": "date.asc",
            }))
            assert prices.splitlines()[:2] == ["ticker,date,close", "AAPL,2024-01-02,185.64"]

            quarters = text_of(await client.call_tool("query_table", {
                "table": "fundamentals", "ticker": "AAPL", "fields": "calendardate,revenue",
                "filters": {"dimension": "ARQ", "calendardate.gte": "2023-01-01", "calendardate.lte": "2023-12-31"},
            }))
            assert len([l for l in quarters.splitlines() if l.startswith("2023-")]) == 4

            saved = text_of(await client.call_tool("save_query", {
                "table": "stocks", "path": "aapl.csv", "ticker": "AAPL", "start": "2024-01-01", "end": "2024-03-31",
            }))
            assert "Wrote 61 rows" in saved
            assert len((tmp_path / "aapl.csv").read_text().splitlines()) == 62

            refused = await client.call_tool("query_table", {"table": "stocks", "ticker": "MRNA"})
            assert refused.is_error and "utm_source=mcp" in text_of(refused)

            outside = await client.call_tool("save_query", {"table": "stocks", "path": "../x.csv", "ticker": "AAPL"})
            assert outside.is_error

            schema = text_of(await client.call_tool("get_schema", {"table": "sp500", "dialect": "sqlite"}))
            assert "CREATE TABLE" in schema

    asyncio.run(run())
