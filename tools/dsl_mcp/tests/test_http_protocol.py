from __future__ import annotations

import asyncio
from pathlib import Path
import sys
import unittest

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from DSL.mcp_bridge import DslMcpBridge, McpRequestDispatcher, PendingMcpRequest  # noqa: E402


class _Scheduler:
    def __call__(self, work):
        if isinstance(work, PendingMcpRequest):
            work.execute()
        else:
            work()


class _Controller:
    def status(self): return {"bridge": "running"}
    def contract(self, section): return {"section": section}
    def list_graphs(self): return {"graphs": []}
    def graph_context(self, graph_id): return {"graph_id": graph_id}
    def graph_parameters(self, graph_id):
        return {"graph_id": graph_id, "parameters_revision": "b" * 64, "target": {"identifier": "Parent"}}
    def create_graph_parameter(self, **arguments): return {"created": arguments}
    def graph_preview(self, graph_id):
        return {"graph_id": graph_id, "mime_type": "image/png", "image_base64": "aGVsbG8="}
    def validate_source(self, source): return {"success": True, "source": source}
    def submit(self, **body): return {"accepted": True, **body}
    def job(self, job_id): return {"job_id": job_id, "state": "succeeded"}
    def cancel_job(self, job_id): return {"job_id": job_id, "state": "cancelled"}


class StandardHttpProtocolTests(unittest.TestCase):
    def test_official_client_initializes_discovers_and_calls_tools(self):
        bridge = DslMcpBridge(_Controller(), McpRequestDispatcher(_Scheduler()), "test-token", port=0)
        bridge.start()

        async def exercise():
            async with httpx.AsyncClient(headers={"Authorization": "Bearer test-token"}) as client:
                async with streamable_http_client(
                    f"http://127.0.0.1:{bridge.port}/mcp", http_client=client, terminate_on_close=False
                ) as (read_stream, write_stream, _get_session_id):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        tools = await session.list_tools()
                        self.assertIn("dsl_validate_source", {tool.name for tool in tools.tools})
                        self.assertIn("dsl_get_graph_preview", {tool.name for tool in tools.tools})
                        self.assertIn("dsl_get_graph_parameters", {tool.name for tool in tools.tools})
                        create_tool = next(tool for tool in tools.tools if tool.name == "dsl_create_graph_parameter")
                        self.assertIn("default_value", create_tool.inputSchema["required"])
                        parameters = await session.call_tool("dsl_get_graph_parameters", {"graph_id": "graph-1"})
                        self.assertIn("Parent", str(parameters.content))
                        created = await session.call_tool("dsl_create_graph_parameter", {
                            "graph_id": "graph-1", "identifier": "strength", "type": "float", "default_value": 0.5,
                            "expected_parameters_revision": "b" * 64, "request_id": "parameter-1",
                            "min": 0.0, "max": 1.0, "clamp": True, "step": 0.05,
                            "visible_if": "input.enabled", "label": "强度", "group": "效果/基础",
                        })
                        self.assertIn("strength", str(created.content))
                        status = await session.call_tool("dsl_status", {})
                        self.assertTrue(status.content)
                        preview = await session.call_tool("dsl_get_graph_preview", {"graph_id": "graph-1"})
                        self.assertTrue(any(item.type == "image" for item in preview.content))

        try:
            asyncio.run(exercise())
        finally:
            bridge.stop()


if __name__ == "__main__":
    unittest.main()
