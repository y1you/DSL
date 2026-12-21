"""Loopback HTTP bridge for controlled DSL MCP operations.

The bridge never touches Designer APIs directly.  Every controller call is
scheduled by the plugin onto Designer's main thread.
"""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from typing import Any, Callable
from urllib.parse import parse_qs, urlparse
from .graph_parameters import graph_parameter_tools


MCP_PROTOCOL_VERSION = "1.0"
MCP_STANDARD_VERSION = "2025-06-18"


class McpBridgeError(RuntimeError):
    def __init__(self, code: str, message: str, status: int = 400, details: Any = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status
        self.details = details

    def as_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"code": self.code, "message": str(self)}
        if self.details is not None:
            result["details"] = self.details
        return result


class PendingMcpRequest:
    def __init__(self, operation: Callable[[], dict[str, Any]]) -> None:
        self.operation = operation
        self.event = threading.Event()
        self.result: dict[str, Any] | None = None
        self.error: BaseException | None = None

    def execute(self) -> None:
        try:
            self.result = self.operation()
        except BaseException as error:
            self.error = error
        finally:
            self.event.set()


class McpRequestDispatcher:
    """Thread-safe queue boundary between HTTP handlers and Designer's UI thread."""

    def __init__(self, schedule: Callable[[PendingMcpRequest], None]) -> None:
        self._schedule = schedule
        self._closed = False
        self._lock = threading.Lock()
        self._pending: set[PendingMcpRequest] = set()

    def submit(self, operation: Callable[[], dict[str, Any]], timeout: float) -> dict[str, Any]:
        request = PendingMcpRequest(operation)
        with self._lock:
            if self._closed:
                raise McpBridgeError("bridge_stopped", "DSL MCP bridge is stopping.", 503)
            self._pending.add(request)
        self._schedule(request)
        if not request.event.wait(timeout):
            with self._lock:
                self._pending.discard(request)
            raise McpBridgeError("main_thread_timeout", "Timed out waiting for the Designer main thread.", 504)
        with self._lock:
            self._pending.discard(request)
        if request.error is not None:
            raise request.error
        assert request.result is not None
        return request.result

    def close(self) -> None:
        with self._lock:
            self._closed = True
            pending = tuple(self._pending)
            self._pending.clear()
        for request in pending:
            request.error = McpBridgeError("bridge_stopped", "DSL MCP bridge is stopping.", 503)
            request.event.set()


class DslMcpBridge:
    """Authenticated loopback JSON bridge used by the external stdio MCP service."""

    def __init__(
        self,
        controller: Any,
        dispatcher: McpRequestDispatcher,
        token: str,
        host: str = "127.0.0.1",
        port: int = 18766,
        timeout: float = 10.0,
    ) -> None:
        if host not in {"127.0.0.1", "localhost", "::1"}:
            raise ValueError("DSL MCP bridge may only listen on a loopback address.")
        if not token:
            raise ValueError("DSL MCP bridge requires an access token.")
        self.controller = controller
        self.dispatcher = dispatcher
        self.token = token
        self.host = host
        self.port = port
        self.timeout = timeout
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        if self._server is not None:
            return
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                try:
                    bridge._authenticate(self)
                    query = {key: values[0] for key, values in parse_qs(parsed.query).items() if values}
                    if parsed.path == "/status":
                        result = bridge.dispatcher.submit(bridge.controller.status, bridge.timeout)
                    elif parsed.path == "/contract":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.contract(query.get("section", "all")), bridge.timeout)
                    elif parsed.path == "/graphs":
                        result = bridge.dispatcher.submit(bridge.controller.list_graphs, bridge.timeout)
                    elif parsed.path == "/context":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.graph_context(query.get("graph_id", "")), bridge.timeout)
                    elif parsed.path == "/parameters":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.graph_parameters(query.get("graph_id", "")), bridge.timeout)
                    elif parsed.path == "/preview":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.graph_preview(query.get("graph_id", "")), max(bridge.timeout, 30.0))
                    elif parsed.path == "/job":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.job(query.get("job_id", "")), bridge.timeout)
                    else:
                        raise McpBridgeError("not_found", "Unknown DSL MCP endpoint.", 404)
                    self._write(200, {"ok": True, "protocol_version": MCP_PROTOCOL_VERSION, "result": result})
                except McpBridgeError as error:
                    self._write(error.status, {"ok": False, "protocol_version": MCP_PROTOCOL_VERSION, "error": error.as_dict()})
                except BaseException as error:
                    self._write(500, {"ok": False, "protocol_version": MCP_PROTOCOL_VERSION, "error": {
                        "code": "bridge_internal_error", "message": f"DSL MCP bridge failed: {type(error).__name__}: {error}"
                    }})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                try:
                    body = bridge._read_json(self)
                    if parsed.path == "/mcp":
                        bridge._authenticate_mcp(self)
                        self._handle_mcp(body)
                        return
                    bridge._authenticate(self)
                    if parsed.path == "/submit":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.submit(**body), bridge.timeout)
                    elif parsed.path == "/parameters/create":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.create_graph_parameter(**body), bridge.timeout)
                    elif parsed.path == "/validate":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.validate_source(str(body.get("source", ""))), bridge.timeout)
                    elif parsed.path == "/cancel":
                        result = bridge.dispatcher.submit(lambda: bridge.controller.cancel_job(str(body.get("job_id", ""))), bridge.timeout)
                    else:
                        raise McpBridgeError("not_found", "Unknown DSL MCP endpoint.", 404)
                    self._write(200, {"ok": True, "protocol_version": MCP_PROTOCOL_VERSION, "result": result})
                except McpBridgeError as error:
                    self._write(error.status, {"ok": False, "protocol_version": MCP_PROTOCOL_VERSION, "error": error.as_dict()})
                except BaseException as error:
                    self._write(500, {"ok": False, "protocol_version": MCP_PROTOCOL_VERSION, "error": {
                        "code": "bridge_internal_error", "message": f"DSL MCP bridge failed: {type(error).__name__}: {error}"
                    }})

            def _handle_mcp(self, body: dict[str, Any]) -> None:
                request_id = body.get("id")
                method = body.get("method")
                params = body.get("params") if isinstance(body.get("params"), dict) else {}
                if not isinstance(method, str):
                    self._write_mcp_error(request_id, -32600, "Invalid MCP request.")
                    return
                if request_id is None and method.startswith("notifications/"):
                    self._write(202, {})
                    return
                if method == "initialize":
                    self._write_mcp_result(request_id, {
                        "protocolVersion": MCP_STANDARD_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": {"name": "Substance Designer DSL", "version": "1.0"},
                    })
                    return
                if method == "ping":
                    self._write_mcp_result(request_id, {})
                    return
                if method == "tools/list":
                    self._write_mcp_result(request_id, {"tools": bridge._standard_tools()})
                    return
                if method == "tools/call":
                    name = params.get("name")
                    arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
                    try:
                        result = bridge._dispatch_standard_tool(str(name), arguments)
                        if name == "dsl_get_graph_preview":
                            preview = dict(result["result"])
                            image_data = preview.pop("image_base64")
                            metadata = {"ok": True, "result": preview}
                            content = [
                                {"type": "text", "text": json.dumps(metadata, ensure_ascii=False)},
                                {"type": "image", "data": image_data, "mimeType": "image/png"},
                            ]
                            self._write_mcp_result(request_id, {"content": content, "structuredContent": metadata})
                        else:
                            content = [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]
                            self._write_mcp_result(request_id, {"content": content, "structuredContent": result})
                    except McpBridgeError as error:
                        content = [{"type": "text", "text": json.dumps({"ok": False, "error": error.as_dict()}, ensure_ascii=False)}]
                        self._write_mcp_result(request_id, {"content": content, "isError": True})
                    return
                self._write_mcp_error(request_id, -32601, f"Unknown MCP method: {method}")

            def _write_mcp_result(self, request_id: Any, result: dict[str, Any]) -> None:
                self._write(200, {"jsonrpc": "2.0", "id": request_id, "result": result})

            def _write_mcp_error(self, request_id: Any, code: int, message: str) -> None:
                self._write(200, {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})

            def _write(self, status: int, payload: dict[str, Any]) -> None:
                encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(encoded)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(encoded)

            def log_message(self, _format: str, *_args: Any) -> None:
                return

        self._server = ThreadingHTTPServer((self.host, self.port), Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, name="DslMcpHTTP", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        server, thread = self._server, self._thread
        self._server = None
        self._thread = None
        self.dispatcher.close()
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _authenticate(self, request: BaseHTTPRequestHandler) -> None:
        if request.headers.get("X-DSL-MCP-Token", "") != self.token:
            raise McpBridgeError("unauthorized", "DSL MCP access token is missing or invalid.", 401)

    def _authenticate_mcp(self, request: BaseHTTPRequestHandler) -> None:
        authorization = request.headers.get("Authorization", "")
        bearer = authorization.removeprefix("Bearer ").strip() if authorization.startswith("Bearer ") else ""
        if bearer != self.token and request.headers.get("X-DSL-MCP-Token", "") != self.token:
            raise McpBridgeError("unauthorized", "Use Authorization: Bearer <DSL_MCP_TOKEN>.", 401)

    def _standard_tools(self) -> list[dict[str, Any]]:
        string = {"type": "string"}
        return [
            {"name": "dsl_status", "description": "Read Designer DSL MCP status and current compiler resource limits.", "inputSchema": {"type": "object", "properties": {}}},
            {"name": "dsl_get_contract", "description": "Read live DSL syntax, functions, examples, input comments, and compiler resource limits.", "inputSchema": {"type": "object", "properties": {"section": string}}},
            {"name": "dsl_list_graphs", "description": "List discovered function graphs.", "inputSchema": {"type": "object", "properties": {}}},
            {"name": "dsl_get_graph_context", "description": "Read the target graph source, revision, diagnostics, and host capabilities.", "inputSchema": {"type": "object", "properties": {"graph_id": string}, "required": ["graph_id"]}},
            *graph_parameter_tools(),
            {"name": "dsl_get_graph_preview", "description": "Optional Pixel Processor PNG preview. Do not call routinely after compile. If DSL samples image inputs, first verify required host inputs are connected; otherwise the image may be misleading. Preview iteration is suitable for sources independent of sampled inputs.", "inputSchema": {"type": "object", "properties": {"graph_id": string}, "required": ["graph_id"]}},
            {"name": "dsl_validate_source", "description": "Validate complete DSL source, including required sampled-input comments, without changing the graph.", "inputSchema": {"type": "object", "properties": {"source": string}, "required": ["source"]}},
            {"name": "dsl_submit_and_compile", "description": "Submit complete DSL source to a revision-checked graph.", "inputSchema": {"type": "object", "properties": {"graph_id": string, "source": string, "expected_revision": string, "request_id": string}, "required": ["graph_id", "source", "expected_revision", "request_id"]}},
            {"name": "dsl_get_job", "description": "Read compile diagnostics and final state.", "inputSchema": {"type": "object", "properties": {"job_id": string}, "required": ["job_id"]}},
            {"name": "dsl_cancel_job", "description": "Cancel an active compile job.", "inputSchema": {"type": "object", "properties": {"job_id": string}, "required": ["job_id"]}},
        ]

    def _dispatch_standard_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        operations = {
            "dsl_status": self.controller.status,
            "dsl_get_contract": lambda: self.controller.contract(str(arguments.get("section", "all"))),
            "dsl_list_graphs": self.controller.list_graphs,
            "dsl_get_graph_context": lambda: self.controller.graph_context(str(arguments.get("graph_id", ""))),
            "dsl_get_graph_parameters": lambda: self.controller.graph_parameters(str(arguments.get("graph_id", ""))),
            "dsl_create_graph_parameter": lambda: self.controller.create_graph_parameter(**arguments),
            "dsl_get_graph_preview": lambda: self.controller.graph_preview(str(arguments.get("graph_id", ""))),
            "dsl_validate_source": lambda: self.controller.validate_source(str(arguments.get("source", ""))),
            "dsl_submit_and_compile": lambda: self.controller.submit(**arguments),
            "dsl_get_job": lambda: self.controller.job(str(arguments.get("job_id", ""))),
            "dsl_cancel_job": lambda: self.controller.cancel_job(str(arguments.get("job_id", ""))),
        }
        operation = operations.get(name)
        if operation is None:
            raise McpBridgeError("unknown_tool", f"Unknown DSL MCP tool: {name}.", 404)
        timeout = max(self.timeout, 30.0) if name == "dsl_get_graph_preview" else self.timeout
        return {"ok": True, "result": self.dispatcher.submit(operation, timeout)}

    @staticmethod
    def _read_json(request: BaseHTTPRequestHandler) -> dict[str, Any]:
        try:
            size = int(request.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise McpBridgeError("invalid_request", "Content-Length must be an integer.") from error
        if size <= 0 or size > 512 * 1024:
            raise McpBridgeError("invalid_request", "Request body must be between 1 byte and 512 KiB.")
        try:
            payload = json.loads(request.rfile.read(size).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise McpBridgeError("invalid_request", "Request body must be valid JSON.") from error
        if not isinstance(payload, dict):
            raise McpBridgeError("invalid_request", "Request body must be a JSON object.")
        return payload
