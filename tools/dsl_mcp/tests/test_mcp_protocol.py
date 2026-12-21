from __future__ import annotations

import asyncio
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


TOOL = Path(__file__).resolve().parents[1]


class _Handler(BaseHTTPRequestHandler):
    def _write(self, result):
        body = json.dumps({"ok": True, "protocol_version": "1.0", "result": result}).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authenticated(self):
        return self.headers.get("X-DSL-MCP-Token") == "test-token"

    def do_GET(self):
        if not self._authenticated():
            self.send_error(401)
            return
        if self.path.startswith("/status"):
            self._write({"bridge": "running", "compiler_available": True, "agent_enabled": True,
                         "compiler_limits": self.server.compiler_limits})
        elif self.path.startswith("/contract"):
            self._write({"rules": {"source": "complete DSL"}, "compiler_limits": self.server.compiler_limits})
        elif self.path.startswith("/graphs"):
            self._write({"graphs": [{"graph_id": "graph-1"}], "active_graph_id": "graph-1"})
        elif self.path.startswith("/context"):
            self._write({"graph_id": "graph-1", "source": "return 1.0;", "revision": "a" * 64,
                         "compiler_limits": self.server.compiler_limits})
        elif self.path.startswith("/parameters"):
            self._write({"graph_id": "graph-1", "target": {"identifier": "Parent"},
                         "parameters_revision": "b" * 64, "parameters": []})
        elif self.path.startswith("/preview"):
            self._write({"graph_id": "graph-1", "mime_type": "image/png", "image_base64": "aGVsbG8="})
        elif self.path.startswith("/job"):
            self._write({"job_id": "job-1", "state": "succeeded", "diagnostics": []})
        else:
            self.send_error(404)

    def do_POST(self):
        if not self._authenticated():
            self.send_error(401)
            return
        size = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(size) or b"{}")
        if self.path == "/submit":
            self._write({"accepted": True, "job": {"job_id": "job-1", "request_id": payload["request_id"], "state": "queued"}})
        elif self.path == "/parameters/create":
            self._write({"graph_id": payload["graph_id"], "created": payload,
                         "target": {"identifier": "Parent"}, "parameters_revision": "c" * 64})
        elif self.path == "/cancel":
            self._write({"job_id": payload["job_id"], "state": "cancelled"})
        else:
            self.send_error(404)

    def log_message(self, _format, *_args):
        return


class McpProtocolTests(unittest.TestCase):
    def test_stdio_tool_discovery_and_bridge_calls(self):
        bridge = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        bridge.compiler_limits = {"max_graph_nodes": 4096}
        thread = threading.Thread(target=bridge.serve_forever, daemon=True)
        thread.start()
        try:
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(TOOL) + os.pathsep + environment.get("PYTHONPATH", "")
            environment["DSL_MCP_URL"] = f"http://127.0.0.1:{bridge.server_address[1]}"
            environment["DSL_MCP_TOKEN"] = "test-token"

            async def exercise():
                params = StdioServerParameters(command=sys.executable, args=["-m", "designer_dsl_mcp.server"], env=environment)
                async with stdio_client(params) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        await session.initialize()
                        names = {tool.name for tool in (await session.list_tools()).tools}
                        self.assertEqual(names, {
                            "dsl_status", "dsl_get_contract", "dsl_list_graphs", "dsl_get_graph_context", "dsl_get_graph_preview",
                            "dsl_submit_and_compile", "dsl_validate_source", "dsl_get_job", "dsl_cancel_job",
                            "dsl_get_graph_parameters", "dsl_create_graph_parameter",
                        })
                        self.assertIn("compiler_available", str((await session.call_tool("dsl_status", {})).content))
                        self.assertIn("complete DSL", str((await session.call_tool("dsl_get_contract", {"section": "rules"})).content))
                        parameters = await session.call_tool("dsl_get_graph_parameters", {"graph_id": "graph-1"})
                        self.assertIn("Parent", str(parameters.content))
                        for kind, default in (("float", 0.5), ("bool", True), ("int2", [2, 3]), ("string", "文本")):
                            arguments = {"graph_id": "graph-1", "identifier": "p_" + kind, "type": kind,
                                         "default_value": default, "expected_parameters_revision": "b" * 64,
                                         "request_id": "parameter-" + kind, "label": "强度", "group": "效果/基础"}
                            if kind == "float":
                                arguments.update(min=0.0, max=1.0, clamp=True, step=0.05, visible_if="input.enabled")
                            response = await session.call_tool("dsl_create_graph_parameter", arguments)
                            payload = json.loads(next(item.text for item in response.content if item.type == "text"))
                            self.assertTrue(payload["ok"])
                            for key, value in arguments.items(): self.assertEqual(payload["result"]["created"][key], value)
                        calls = [
                            ("dsl_status", {}),
                            ("dsl_get_graph_context", {"graph_id": "graph-1"}),
                            *[("dsl_get_contract", {"section": section})
                              for section in ("all", "rules", "syntax", "functions", "examples")],
                        ]
                        for name, arguments in calls:
                            with self.subTest(tool=name, arguments=arguments):
                                response = await session.call_tool(name, arguments)
                                payload = json.loads(next(item.text for item in response.content if item.type == "text"))
                                self.assertTrue(payload["ok"])
                                self.assertEqual(payload["result"]["compiler_limits"], bridge.compiler_limits)
                                if name == "dsl_status":
                                    self.assertTrue(payload["result"]["agent_enabled"])
                        self.assertIn("image_base64", str((await session.call_tool("dsl_get_graph_preview", {"graph_id": "graph-1"})).content))
                        submitted = await session.call_tool("dsl_submit_and_compile", {
                            "graph_id": "graph-1", "source": "return 1.0;", "expected_revision": "a" * 64, "request_id": "request-1",
                        })
                        self.assertIn("job-1", str(submitted.content))
                        self.assertIn("succeeded", str((await session.call_tool("dsl_get_job", {"job_id": "job-1"})).content))
            asyncio.run(exercise())
        finally:
            bridge.shutdown()
            bridge.server_close()
            thread.join(1)


if __name__ == "__main__":
    unittest.main()
