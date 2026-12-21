"""Regression tests for the authenticated DSL MCP bridge and job controller."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "designer_plugin" / "DSL"))

from DSL.mcp_bridge import DslMcpBridge, McpRequestDispatcher, PendingMcpRequest  # noqa: E402
from DSL.mcp_service import DslMcpController, graph_tab_code, source_revision  # noqa: E402
from DSL.plugin import DslPlugin  # noqa: E402


class _ImmediateScheduler:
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
    def graph_preview(self, graph_id): return {"graph_id": graph_id, "image_base64": "aGVsbG8=", "mime_type": "image/png"}
    def job(self, job_id): return {"job_id": job_id}
    def submit(self, **body): return {"accepted": True, **body}
    def cancel_job(self, job_id): return {"job_id": job_id, "state": "cancelled"}
    def validate_source(self, source): return {"success": True, "source": source}


class _Graph:
    def __init__(self, identifier="graph", handle=None, url=""):
        self.identifier = identifier
        self.mHandle = handle
        self.url = url
        self.source = "float value = 0.5;\nreturn value;"

    def getIdentifier(self): return self.identifier
    def getUrl(self): return self.url


class _Api:
    def is_function_graph(self, _graph): return True
    def graph_key(self, graph): return f"url:{graph.url}" if graph.url else (f"handle:{graph.mHandle}" if graph.mHandle is not None else graph.identifier)
    def graph_type_label(self, _graph): return "Function graph"
    def load_graph_source(self, graph): return graph.source
    def function_graph_pos_context(self, _graph): return False, "sbs::compositing::valueprocessor.function"
    def lower_graph_ir(self, graph, graph_ir):
        graph.ir = graph_ir
        return len(graph_ir.get("nodes", ()))
    def save_graph_source(self, graph, source, **_kwargs): graph.source = source


class _Ui:
    def __init__(self, graph): self.graph = graph
    def getCurrentGraph(self): return self.graph


class McpBridgeTests(unittest.TestCase):
    def test_parameter_creation_through_standard_and_legacy_http(self):
        from tests.test_graph_parameters import GraphParameters, ParameterGraph, sdk_api
        from DSL.designer_api import DesignerApi
        graph, owner = _Graph("parameters"), ParameterGraph()
        api, boundary = _Api(), GraphParameters(sdk_api())
        api.graph_parameter_owner = lambda target: owner
        api.read_graph_parameters = boundary.read
        api.create_graph_parameter = boundary.create
        api._same_graph = DesignerApi._same_graph
        controller = DslMcpController(api, _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        bridge = DslMcpBridge(controller, McpRequestDispatcher(_ImmediateScheduler()), "secret", port=0)
        bridge.start()
        base = f"http://127.0.0.1:{bridge.port}"
        try:
            def request(path, payload=None):
                req = Request(base + path, data=json.dumps(payload).encode() if payload is not None else None,
                              headers={"X-DSL-MCP-Token": "secret", "Authorization": "Bearer secret", "Content-Type": "application/json"})
                with urlopen(req, timeout=2) as response: return json.loads(response.read())
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/parameters?graph_id=" + record.graph_id, timeout=2)
            self.assertEqual(caught.exception.code, 401)
            snapshot = request("/parameters?graph_id=" + record.graph_id)["result"]
            arguments = {"graph_id": record.graph_id, "identifier": "strength", "type": "float", "default_value": 0.5,
                         "expected_parameters_revision": snapshot["parameters_revision"], "request_id": "param-1",
                         "min": 0.0, "max": 1.0, "clamp": True, "step": 0.05,
                         "visible_if": "input.enabled", "label": "强度", "group": "效果/基础"}
            result = request("/mcp", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": "dsl_create_graph_parameter", "arguments": arguments}})["result"]
            payload = result["structuredContent"]
            self.assertEqual(json.loads(result["content"][0]["text"]), payload)
            self.assertEqual(payload["result"]["created"]["label"], "强度")
            self.assertEqual(payload["result"]["target"]["identifier"], "Parent")
            arguments.update(identifier="stale", request_id="param-2")
            result = request("/mcp", {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                      "params": {"name": "dsl_create_graph_parameter", "arguments": arguments}})["result"]
            self.assertTrue(result["isError"])
            self.assertIn("parameters_revision_conflict", result["content"][0]["text"])
            snapshot = request("/parameters?graph_id=" + record.graph_id)["result"]
            result = request("/parameters/create", {"graph_id": record.graph_id, "identifier": "enabled", "type": "bool",
                                                    "default_value": True, "request_id": "param-3",
                                                    "expected_parameters_revision": snapshot["parameters_revision"]})
            self.assertTrue(result["result"]["created"]["default_value"])
            self.assertEqual(set(owner.props), {"strength", "enabled"})
            self.assertEqual(graph.source, "float value = 0.5;\nreturn value;")
        finally:
            bridge.stop()

    def test_standard_mcp_reports_compiler_limits_in_text_and_structured_results(self):
        graph = _Graph("limits")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        bridge = DslMcpBridge(controller, McpRequestDispatcher(_ImmediateScheduler()), "secret", port=0)
        bridge.start()
        try:
            for name, arguments in (
                ("dsl_status", {}),
                ("dsl_get_contract", {"section": "rules"}),
                ("dsl_get_graph_context", {"graph_id": record.graph_id}),
            ):
                request = Request(
                    f"http://127.0.0.1:{bridge.port}/mcp",
                    data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                     "params": {"name": name, "arguments": arguments}}).encode(),
                    headers={"Authorization": "Bearer secret", "Content-Type": "application/json"},
                    method="POST",
                )
                with urlopen(request, timeout=2) as response:
                    result = json.loads(response.read())["result"]
                text_result = json.loads(result["content"][0]["text"])
                self.assertEqual(text_result, result["structuredContent"])
                self.assertTrue(text_result["ok"])
                if name != "dsl_get_graph_context":
                    self.assertEqual(text_result["result"]["compiler_limits"]["max_graph_nodes"], 4096)
        finally:
            bridge.stop()

    def test_authenticated_get_and_post(self):
        bridge = DslMcpBridge(_Controller(), McpRequestDispatcher(_ImmediateScheduler()), "secret", port=0)
        bridge.start()
        base = f"http://127.0.0.1:{bridge.port}"
        try:
            with self.assertRaises(HTTPError) as caught:
                urlopen(base + "/status", timeout=1)
            self.assertEqual(caught.exception.code, 401)
            request = Request(base + "/contract?section=syntax", headers={"X-DSL-MCP-Token": "secret"})
            with urlopen(request, timeout=1) as response:
                self.assertEqual(json.loads(response.read())["result"]["section"], "syntax")
            request = Request(
                base + "/submit",
                data=json.dumps({"graph_id": "a", "source": "return 1.0;", "expected_revision": "x", "request_id": "r"}).encode(),
                headers={"X-DSL-MCP-Token": "secret", "Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=1) as response:
                self.assertTrue(json.loads(response.read())["result"]["accepted"])
        finally:
            bridge.stop()

    def test_standard_mcp_http_initialize_list_and_call(self):
        bridge = DslMcpBridge(_Controller(), McpRequestDispatcher(_ImmediateScheduler()), "secret", port=0)
        bridge.start()
        base = f"http://127.0.0.1:{bridge.port}/mcp"
        try:
            def call(payload):
                request = Request(
                    base,
                    data=json.dumps(payload).encode(),
                    headers={"Authorization": "Bearer secret", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
                    method="POST",
                )
                with urlopen(request, timeout=1) as response:
                    return json.loads(response.read())
            initialized = call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            self.assertEqual(initialized["result"]["serverInfo"]["name"], "Substance Designer DSL")
            tools = call({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
            self.assertIn("dsl_validate_source", {item["name"] for item in tools["result"]["tools"]})
            self.assertIn("dsl_get_graph_preview", {item["name"] for item in tools["result"]["tools"]})
            preview_tool = next(item for item in tools["result"]["tools"] if item["name"] == "dsl_get_graph_preview")
            self.assertIn("verify required host inputs are connected", preview_tool["description"])
            result = call({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "dsl_status", "arguments": {}}})
            self.assertTrue(json.loads(result["result"]["content"][0]["text"])["ok"])
            preview = call({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {
                "name": "dsl_get_graph_preview", "arguments": {"graph_id": "graph_1"}}})
            self.assertEqual(preview["result"]["content"][1], {
                "type": "image", "data": "aGVsbG8=", "mimeType": "image/png"})
            self.assertNotIn("image_base64", preview["result"]["structuredContent"]["result"])
        finally:
            bridge.stop()


class McpControllerTests(unittest.TestCase):
    def test_mcp_rejects_sampled_source_without_input_instructions(self):
        graph = _Graph("pixel")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        source = 'float4 color = sample_color(uv, 0, 0);\nreturn color;'
        with patch("DSL.mcp_service.native_texture_sample_slots", return_value={0}):
            validation = controller.validate_source(source)
            self.assertFalse(validation["success"])
            self.assertEqual(validation["diagnostics"][0]["code"], "DSL_DOC001")
            with self.assertRaises(Exception) as caught:
                controller.submit(record.graph_id, source, source_revision(graph.source), "sample-1")
        self.assertEqual(getattr(caught.exception, "code", None), "source_documentation_missing")

    def test_mcp_accepts_documented_sampled_source(self):
        from types import SimpleNamespace
        graph = _Graph("pixel")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        source = (
            "// Agent texture slots: 0=base color\n"
            "// Input 0: connect=color image; purpose=provides albedo; notes=UV uses $pos.\n"
            'float4 color = sample_color(uv, 0, 0);\nreturn color;'
        )
        with patch("DSL.mcp_service.native_texture_sample_slots", return_value={0}), \
                patch("DSL.mcp_service.compile_source", return_value=SimpleNamespace(success=True, diagnostics=(), graph_ir={})), \
                patch("DSL.mcp_service.threading.Thread"):
            self.assertTrue(controller.validate_source(source)["success"])
            self.assertTrue(controller.submit(record.graph_id, source, source_revision(graph.source), "sample-2")["accepted"])

    def test_contract_warns_that_sampling_capability_is_not_a_connection(self):
        graph = _Graph("pixel")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        rule = controller.contract("rules")["rules"]["visual_preview"]
        self.assertIn("expected_inputs.sampling", rule)
        self.assertIn("sample_gray/sample_color", rule)
        self.assertIn("skip visual evaluation", rule)
        comments = controller.contract("rules")["rules"]["source_comments"]
        self.assertIn("// Input N: connect=", comments)
        self.assertIn("// Parameter name:", comments)

    def test_preview_uses_explicit_registered_graph_id(self):
        first, second = _Graph("first"), _Graph("second")
        ui = _Ui(second)
        controller = DslMcpController(_Api(), ui, _ImmediateScheduler())
        target = controller.register_graph(first)
        with patch("DSL.visual_preview.capture_graph_preview", return_value={
            "available": True, "image_base64": "aGVsbG8="}) as capture:
            preview = controller.graph_preview(target.graph_id)
        capture.assert_called_once_with(first)
        self.assertEqual(preview["graph_id"], target.graph_id)
        self.assertEqual(preview["editor_revision"], source_revision(first.source))
        self.assertEqual(preview["sampled_input_connections"], "unverified")

    def test_graph_list_exposes_tab_code_for_full_graph_id(self):
        graph = _Graph("a")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        item = controller.list_graphs()["graphs"][0]
        self.assertEqual(item["graph_id"], record.graph_id)
        self.assertEqual(item["tab_code"], graph_tab_code(record.graph_key))
        self.assertEqual(len(item["tab_code"]), 8)

    def test_graph_context_exposes_read_only_host_input_capabilities(self):
        graph = _Graph("pixel")
        api = _Api()
        api.function_graph_host_context = lambda _graph: {"label": "Pixel processor", "kind": "pixel_processor"}
        api.function_input_capabilities = lambda _graph: (True, True)
        controller = DslMcpController(api, _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        context = controller.graph_context(record.graph_id)
        self.assertEqual(context["host_path"], "Pixel processor")
        self.assertEqual(context["expected_inputs"], {"pos": True, "sampling": True})

    def test_cancelled_job_never_writes_and_other_graph_can_complete(self):
        from types import SimpleNamespace
        api = _Api()
        first, second = _Graph("a"), _Graph("b")
        controller = DslMcpController(api, _Ui(first), _ImmediateScheduler())
        a, b = controller.register_graph(first), controller.register_graph(second)
        with patch("DSL.mcp_service.threading.Thread"):
            j1 = controller.submit(a.graph_id, "return 0.2;", source_revision(first.source), "manual-a", origin="manual")["job"]
            j2 = controller.submit(b.graph_id, "return 0.3;", source_revision(second.source), "agent-b", origin="agent")["job"]
        controller.cancel_job(j1["job_id"])
        response = SimpleNamespace(success=True, diagnostics=(), graph_ir={"nodes": []})
        controller._finish_compile(j1["job_id"], response)
        controller._finish_compile(j2["job_id"], response)
        self.assertFalse(hasattr(first, "ir"))
        self.assertEqual(second.source, "return 0.3;")
        snapshot = controller.diagnostic_snapshot()
        self.assertEqual({job["origin"] for job in snapshot["jobs"]}, {"manual", "agent"})
        self.assertTrue(all("source" not in job for job in snapshot["jobs"]))

    def test_closed_manager_rejects_new_jobs(self):
        graph = _Graph("a")
        controller = DslMcpController(_Api(), _Ui(graph), _ImmediateScheduler())
        record = controller.register_graph(graph)
        controller.close()
        with self.assertRaises(Exception) as caught:
            controller.submit(record.graph_id, "return 1.0;", source_revision(graph.source), "closed")
        self.assertEqual(caught.exception.code, "service_closed")

    def test_mcp_target_is_explicit_and_independent_of_designer_and_editor_selection(self):
        from types import SimpleNamespace
        first, second = _Graph("a"), _Graph("b")
        ui = _Ui(first)
        api = _Api()
        controller = DslMcpController(api, ui, _ImmediateScheduler(), editor_graph_key=lambda: "a")
        a, b = controller.register_graph(first), controller.register_graph(second)
        ui.graph = second
        listing = controller.list_graphs()
        self.assertEqual(listing["active_graph_id"], b.graph_id)
        self.assertEqual(listing["editor_active_graph_id"], a.graph_id)
        with patch("DSL.mcp_service.threading.Thread"):
            accepted = controller.submit(a.graph_id, "return 0.2;", source_revision(first.source), "request-a")
        controller._finish_compile(accepted["job"]["job_id"], SimpleNamespace(success=True, diagnostics=(), graph_ir={"nodes": []}))
        self.assertEqual(first.source, "return 0.2;")
        self.assertFalse(hasattr(second, "ir"))

    def test_mcp_source_or_identity_change_during_compile_prevents_graph_write(self):
        from types import SimpleNamespace
        for change in ("source", "identity"):
            with self.subTest(change=change):
                graph = _Graph("a")
                api = _Api()
                controller = DslMcpController(api, _Ui(graph), _ImmediateScheduler(), on_result=lambda graph, job: None)
                record = controller.register_graph(graph)
                with patch("DSL.mcp_service.threading.Thread"):
                    accepted = controller.submit(record.graph_id, "return 0.2;", source_revision(graph.source), "request-a")
                if change == "source": graph.source = "return 0.9; // changed draft"
                else: graph.identifier = "another-graph"
                controller._finish_compile(accepted["job"]["job_id"], SimpleNamespace(success=True, diagnostics=(), graph_ir={}))
                self.assertFalse(hasattr(graph, "ir"))
                self.assertEqual(controller.job(accepted["job"]["job_id"])["state"], "conflict")

    def test_read_only_registration_never_rebinds_known_target_to_uuid_copy(self):
        original, copied = _Graph("marker:copied"), _Graph("marker:copied")
        controller = DslMcpController(_Api(), _Ui(original), _ImmediateScheduler())
        first = controller.register_graph(original)
        same_key = controller.register_graph(copied)
        self.assertEqual(same_key.graph_id, first.graph_id)
        self.assertIs(same_key.graph, original)

    def test_uninitialized_graph_is_not_registered_using_transient_fallback(self):
        api = _Api()
        api.mcp_graph_key = lambda graph: None
        controller = DslMcpController(api, _Ui(_Graph()), _ImmediateScheduler())
        self.assertEqual(controller.list_graphs()["graphs"], [])

    def test_context_revision_submission_and_structured_compile_failure(self):
        graph = _Graph()
        api = _Api()
        controller = DslMcpController(api, _Ui(graph), _ImmediateScheduler())
        record = controller.observe_current_graph()
        assert record is not None
        context = controller.graph_context(record.graph_id)
        self.assertEqual(context["revision"], source_revision(graph.source))
        with patch("DSL.mcp_service.compile_source") as compile_source:
            compile_source.return_value = type("Response", (), {
                "success": False,
                "diagnostics": ({"code": "DSL1001", "severity": "Error", "message": "bad source", "line": 1, "column": 1},),
            })()
            accepted = controller.submit(record.graph_id, "float bad = ;", context["revision"], "request-1")
            job_id = accepted["job"]["job_id"]
            deadline = time.monotonic() + 1
            while controller.job(job_id)["state"] in {"queued", "compiling", "lowering"} and time.monotonic() < deadline:
                time.sleep(0.005)
        result = controller.job(job_id)
        self.assertEqual(result["state"], "failed")
        self.assertEqual(result["diagnostics"][0]["code"], "DSL1001")
        with self.assertRaises(Exception) as caught:
            controller.submit(record.graph_id, "return 1.0;", "0" * 64, "request-2")
        self.assertEqual(getattr(caught.exception, "code", None), "revision_conflict")

    def test_empty_identifiers_with_distinct_handles_get_distinct_graph_ids(self):
        first = _Graph("", handle=101)
        second = _Graph("", handle=202)
        api = _Api()
        controller = DslMcpController(api, _Ui(first), _ImmediateScheduler())
        first_record = controller.register_graph(first)
        second_record = controller.register_graph(second)
        self.assertNotEqual(first_record.graph_id, second_record.graph_id)
        self.assertEqual(len(controller.list_graphs()["graphs"]), 2)

    def test_same_resource_url_with_distinct_wrapper_handles_keeps_one_graph(self):
        api = _Api()
        first_graph = _Graph("", handle=101, url="pkg://graph/function")
        controller = DslMcpController(api, _Ui(first_graph), _ImmediateScheduler())
        first = controller.register_graph(first_graph)
        second = controller.register_graph(_Graph("", handle=202, url="pkg://graph/function"))
        self.assertEqual(first.graph_id, second.graph_id)
        self.assertEqual(len(controller.list_graphs()["graphs"]), 1)


class PluginGraphViewTests(unittest.TestCase):
    def test_http_disabled_keeps_local_compile_manager(self):
        plugin = DslPlugin()
        plugin._api = _Api()
        # Windows drops empty Git config values when patch.dict restores os.environ.
        with patch("DSL.plugin.os", environ={"DSL_MCP_ENABLED": "0"}), patch("DSL.plugin.DslMcpBridge") as bridge:
            plugin._start_mcp(_Ui(_Graph()))
            self.assertIsNotNone(plugin._mcp_controller)
            self.assertIsNone(plugin._mcp_bridge)
            bridge.assert_not_called()
        plugin.uninitialize()

    def test_identity_failure_never_reaches_editor_or_fallback_graph_key(self):
        from DSL.graph_identity import GraphIdentityError

        class Api:
            def ensure_editor_graph_key(self, graph):
                raise GraphIdentityError("test: unreadable marker")

            def graph_key(self, graph):
                raise AssertionError("Must not fall back to handle identity")

        class Editor:
            def add_graph_tab(self, *args, **kwargs):
                raise AssertionError("Must not add an unverified graph")

        plugin = DslPlugin()
        plugin._api = Api()
        plugin._editor_window = Editor()
        with patch("builtins.print") as log:
            plugin._open_editor(object())
        self.assertIn("open blocked", log.call_args.args[0])

    def test_graph_view_callback_never_creates_editor_tabs(self):
        class Api:
            @staticmethod
            def is_function_graph(_graph):
                return True

        class Controller:
            def __init__(self):
                self.registered = []

            def register_graph(self, graph):
                self.registered.append(graph)

        class Editor:
            @staticmethod
            def add_graph_tab(*_args, **_kwargs):
                raise AssertionError("Graph-view callbacks must not create DSL editor tabs.")

        class Ui:
            def __init__(self):
                self.graph = object()
                self.toolbars = []

            def getGraphFromGraphViewID(self, _graph_view_id):
                return self.graph

            def addToolbarToGraphView(self, *args, **kwargs):
                self.toolbars.append((args, kwargs))

        plugin = DslPlugin()
        plugin._api = Api()
        plugin._mcp_controller = Controller()
        plugin._editor_window = Editor()
        ui = Ui()
        with patch("DSL.plugin.DslToolBar", return_value=object()), patch("DSL.plugin.QIcon", return_value=object()):
            # Designer can recreate a graph view while restoring its workspace.
            plugin._on_graph_view_created(17, ui)
            plugin._on_graph_view_created(17, ui)
        self.assertEqual(plugin._mcp_controller.registered, [])
        self.assertEqual(len(ui.toolbars), 2)

    def test_open_editor_uses_verified_identity_not_the_reused_graph_view(self):
        class Api:
            @staticmethod
            def ensure_editor_graph_key(graph):
                return graph.key

        class Graph:
            def __init__(self, key):
                self.key = key

        class Editor:
            def __init__(self):
                self.calls = []

            def add_graph_tab(self, graph, **kwargs):
                self.calls.append((graph, kwargs))

            @staticmethod
            def isVisible(): return True
            @staticmethod
            def isMinimized(): return False
            @staticmethod
            def raise_(): pass
            @staticmethod
            def activateWindow(): pass

        plugin = DslPlugin()
        plugin._api = Api()
        plugin._editor_window = Editor()
        plugin._open_editor(Graph("owner:A-node.perpixel"))
        plugin._open_editor(Graph("owner:B-node.perpixel"))
        self.assertEqual(
            [call[1]["tab_key"] for call in plugin._editor_window.calls],
            ["owner:A-node.perpixel", "owner:B-node.perpixel"],
        )


if __name__ == "__main__":
    unittest.main()
