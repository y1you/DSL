"""通过真实 stdio MCP 会话验证 DSL 插件桥接的只读链路。"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
from typing import Any

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


_EXPECTED_TOOLS = {
    "dsl_status", "dsl_get_contract", "dsl_list_graphs", "dsl_get_graph_context",
    "dsl_validate_source", "dsl_submit_and_compile", "dsl_get_job", "dsl_cancel_job",
    "dsl_get_graph_preview", "dsl_get_graph_parameters", "dsl_create_graph_parameter",
}


def _json_result(call_result: Any) -> dict[str, Any]:
    for content in call_result.content:
        text = getattr(content, "text", None)
        if isinstance(text, str):
            value = json.loads(text)
            if isinstance(value, dict):
                return value
    raise RuntimeError("MCP 工具没有返回 JSON 对象。")


async def verify() -> dict[str, Any]:
    environment = os.environ.copy()
    package_root = str(Path(__file__).resolve().parents[1])
    python_path = environment.get("PYTHONPATH")
    environment["PYTHONPATH"] = package_root if not python_path else package_root + os.pathsep + python_path
    parameters = StdioServerParameters(command=sys.executable, args=["-m", "designer_dsl_mcp.server"], env=environment)
    async with stdio_client(parameters) as (read_stream, write_stream):
        async with ClientSession(read_stream, write_stream) as session:
            await session.initialize()
            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            if names != _EXPECTED_TOOLS:
                raise RuntimeError(f"MCP 工具列表不匹配：{sorted(names)}")
            status = _json_result(await session.call_tool("dsl_status", {}))
            contract = _json_result(await session.call_tool("dsl_get_contract", {"section": "rules"}))
            graphs = _json_result(await session.call_tool("dsl_list_graphs", {}))
            active_id = graphs.get("result", {}).get("active_graph_id") if graphs.get("ok") else None
            context = _json_result(await session.call_tool("dsl_get_graph_context", {"graph_id": active_id})) if active_id else None
    for name, payload in (("状态", status), ("规范", contract), ("图列表", graphs)):
        if not payload.get("ok"):
            raise RuntimeError(f"{name}调用失败：{payload.get('error')}")
    if context is not None and not context.get("ok"):
        raise RuntimeError(f"函数图上下文调用失败：{context.get('error')}")
    result = graphs["result"]
    return {
        "tools": sorted(names),
        "active_graph_id": result.get("active_graph_id"),
        "graph_count": len(result.get("graphs", [])),
        "compiler_available": status["result"].get("compiler_available"),
        "contract_rules": bool(contract["result"].get("rules")),
        "context_read": context is not None,
    }


def main() -> None:
    try:
        summary = asyncio.run(verify())
    except Exception as error:
        print(f"DSL MCP 验证失败：{error}", file=sys.stderr)
        raise SystemExit(1) from error
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
