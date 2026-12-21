"""Designer lifecycle integration kept separate from compiler code."""

from __future__ import annotations

from functools import partial
import os
from pathlib import Path
import secrets
from typing import Any

try:
    import sd
    from PySide6.QtCore import QObject, QSettings, Signal, Slot
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QMessageBox, QToolBar
except ImportError:
    sd = None
    QObject = object
    Signal = None
    def Slot(*_args, **_kwargs):
        return lambda function: function
    QIcon = None
    QSettings = None
    QMessageBox = None
    QToolBar = object

from .designer_api import DesignerApi
from .compiler import native_editor_startup_error
from .graph_identity import GraphIdentityError
from .lowering import refresh_designer_errors
from .mcp_bridge import DslMcpBridge, McpRequestDispatcher, PendingMcpRequest
from .mcp_service import DslMcpController


PLUGIN_BUILD = "2026-09-23-host-inputs"


if Signal is not None:
    class _McpScheduler(QObject):
        requested = Signal(object)

        def __init__(self) -> None:
            super().__init__()
            self.requested.connect(self._execute)

        @Slot(object)
        def _execute(self, work: Any) -> None:
            if isinstance(work, PendingMcpRequest):
                work.execute()
            elif callable(work):
                work()

        def submit(self, work: Any) -> None:
            self.requested.emit(work)
else:
    class _McpScheduler:  # pragma: no cover - Designer always provides Qt
        def submit(self, work: Any) -> None:
            if isinstance(work, PendingMcpRequest):
                work.execute()
            elif callable(work):
                work()


class DslToolBar(QToolBar):
    """Toolbar that opens a DSL editor for the active function graph."""

    def __init__(self, graph_view_id: int, qt_ui_manager: Any, open_editor: Any) -> None:
        super().__init__(parent=qt_ui_manager.getMainWindow())
        self._graph_view_id = graph_view_id
        self._qt_ui_manager = qt_ui_manager
        self._open_editor_callback = open_editor
        action = self.addAction("DSL")
        action.setToolTip("Open DSL function graph editor")
        action.triggered.connect(self._open_editor)

    def _open_editor(self) -> None:
        graph = self._qt_ui_manager.getGraphFromGraphViewID(self._graph_view_id)
        if graph is None:
            return
        self._open_editor_callback(graph)


class DslPlugin:
    """Owns Designer callback registrations for the lifetime of the plugin."""

    def __init__(self) -> None:
        self._api: DesignerApi | None = None
        self._callback_id: int | None = None
        self._editors: dict[str, Any] = {}
        self._editor_window: Any | None = None
        self._mcp_scheduler: _McpScheduler | None = None
        self._mcp_controller: DslMcpController | None = None
        self._mcp_bridge: DslMcpBridge | None = None
        self._mcp_token: str | None = None

    def initialize(self) -> None:
        if sd is None:
            raise RuntimeError("The DSL plugin must be loaded by Substance 3D Designer.")
        print(f"[DSL] build: {PLUGIN_BUILD}")

        context = sd.getContext()
        application = context.getSDApplication()
        qt_ui_manager = application.getQtForPythonUIMgr()
        refresh_designer_errors(sd)
        self._api = DesignerApi(sd, application.getUIMgr(), qt_ui_manager)
        for diagnostic in self._api.compatibility_diagnostics():
            print(f"[DSL] {diagnostic}")
        if not self._api.compatibility_report()["compatible"]:
            return
        self._start_mcp(application.getUIMgr())
        self._callback_id = qt_ui_manager.registerGraphViewCreatedCallback(
            partial(self._on_graph_view_created, qt_ui_manager=qt_ui_manager)
        )

    def uninitialize(self) -> None:
        bridge = self._mcp_bridge
        self._mcp_bridge = None
        if bridge is not None:
            bridge.stop()
        controller = self._mcp_controller
        self._mcp_controller = None
        if controller is not None:
            controller.close()
        self._mcp_scheduler = None
        self._mcp_token = None
        if self._callback_id is not None and self._api is not None:
            self._api.unregister_callback(self._callback_id)
        self._callback_id = None
        self._api = None
        self._editors.clear()
        self._editor_window = None

    def _open_editor(self, graph: Any) -> None:
        if self._api is None:
            return
        diagnostic = native_editor_startup_error()
        if diagnostic is not None:
            self._show_native_startup_error(diagnostic)
            return
        try:
            graph_key = self._api.ensure_editor_graph_key(graph)
        except GraphIdentityError as error:
            print(f"[DSL tabs] open blocked: {error}")
            return
        print(f"[DSL tabs] open key={graph_key}")
        if self._mcp_controller is not None:
            self._mcp_controller.register_graph(graph)
        editor = self._editor_window
        if editor is not None:
            editor.add_graph_tab(graph, select=True, tab_key=graph_key)
            self._editors[graph_key] = editor
            if not editor.isVisible():
                editor.show()
            if editor.isMinimized():
                editor.showNormal()
            editor.raise_()
            editor.activateWindow()
            return
        from .editor import DslEditorWindow

        editor = DslEditorWindow(
            self._api.main_window(), graph, self._api, self._mcp_controller,
            self._mcp_connection_info(), tab_key=graph_key,
        )
        self._editor_window = editor
        self._editors[graph_key] = editor
        editor.graph_tab_closed.connect(lambda key: self._editors.pop(key, None))
        editor.closed.connect(self._clear_editor_window)
        editor.destroyed.connect(lambda _=None: self._clear_editor_window())
        editor.show()

    def _show_native_startup_error(self, diagnostic: dict[str, Any]) -> None:
        details = f"{diagnostic['code']}: {diagnostic['message']}"
        print(f"[DSL] {details} {diagnostic['suggestion']}")
        if QMessageBox is None:
            return
        language = str(QSettings().value("DslEditorWindow/language", "en"))
        if language == "zh":
            message = (
                "DSL 原生模块不可用，暂时无法打开编辑器。\n\n"
                f"{details}\n\n"
                "请安装同一版本的完整插件包，然后重启 Designer。"
                "若仍无法打开，请记录上方错误信息及 Designer 版本。"
            )
            title = "DSL 无法打开"
        else:
            message = (
                "The native DSL module is unavailable; the editor cannot open.\n\n"
                f"{details}\n\n"
                "Install the complete matching plugin package and restart Designer. "
                "If the problem persists, record the error above and your Designer version."
            )
            title = "Cannot open DSL"
        QMessageBox.warning(self._api.main_window(), title, message)

    def _clear_editor_window(self) -> None:
        self._editors.clear()
        self._editor_window = None

    def _on_graph_view_created(self, graph_view_id: int, qt_ui_manager: Any) -> None:
        if self._api is None:
            return
        graph = qt_ui_manager.getGraphFromGraphViewID(graph_view_id)
        if not self._api.is_function_graph(graph):
            return
        # Graph-view creation can happen again while Designer restores a
        # workspace.  It installs the per-view button only; editor tabs are
        # deliberately created by that button's explicit user action.
        toolbar = DslToolBar(graph_view_id, qt_ui_manager, self._open_editor)
        icon_path = Path(__file__).with_name("dsl-icon.svg")
        qt_ui_manager.addToolbarToGraphView(
            graph_view_id,
            toolbar,
            icon=QIcon(str(icon_path)),
            tooltip="DSL Function Graph Editor",
        )

    def _start_mcp(self, ui_manager: Any) -> None:
        if self._api is None or self._mcp_controller is not None:
            return
        scheduler = _McpScheduler()
        controller = DslMcpController(
            self._api, ui_manager, scheduler.submit,
            source_for_graph=self._mcp_source_for_graph, on_result=self._mcp_result,
            editor_graph_key=lambda: self._editor_window.graph_runtime_key() if self._editor_window else None,
        )
        self._mcp_scheduler = scheduler
        self._mcp_controller = controller
        if os.environ.get("DSL_MCP_ENABLED", "1").strip().lower() in {"0", "false", "off"}:
            print("[DSL MCP] disabled by DSL_MCP_ENABLED.")
            return
        host = os.environ.get("DSL_MCP_HOST", "127.0.0.1")
        try:
            port = int(os.environ.get("DSL_MCP_PORT", "18766"))
        except ValueError:
            port = 18766
        token = os.environ.get("DSL_MCP_TOKEN") or secrets.token_urlsafe(32)
        bridge = DslMcpBridge(controller, McpRequestDispatcher(scheduler.submit), token, host=host, port=port)
        try:
            bridge.start()
        except OSError as error:
            print(f"[DSL MCP] could not start on {host}:{port}: {error}")
            return
        self._mcp_scheduler = scheduler
        self._mcp_controller = controller
        self._mcp_bridge = bridge
        self._mcp_token = token
        # The SDK exposes a graph-view-created callback but no current-graph
        # changed callback.  Do not poll getCurrentGraph() to mutate editor
        # tabs: it returns transient wrappers and can produce duplicate tabs.
        # MCP discovers the current graph when its tools are actually called.
        print(f"[DSL MCP] standard MCP listening on http://{host}:{bridge.port}/mcp")
        print(f"[DSL MCP] legacy adapter bridge on http://{host}:{bridge.port}")
        print(f"[DSL MCP] token: {token}")

    def _mcp_connection_info(self) -> dict[str, str]:
        bridge = self._mcp_bridge
        if bridge is None:
            return {}
        return {
            "plugin_build": PLUGIN_BUILD,
            "token": self._mcp_token or "",
            "public_url": f"http://{bridge.host}:{bridge.port}/mcp",
        }

    def _mcp_source_for_graph(self, graph: Any) -> str:
        if self._api is None:
            return ""
        editor = self._editors.get(self._api.graph_key(graph))
        if editor is not None:
            return editor.mcp_source_for_graph(graph)
        if self._editor_window is not None:
            return self._editor_window.mcp_source_for_graph(graph)
        return self._api.load_graph_source(graph) or ""

    def _mcp_result(self, graph: Any, job: Any) -> None:
        if self._api is None:
            return
        editor = self._editors.get(self._api.graph_key(graph))
        if editor is not None:
            editor.apply_mcp_job_for_graph(graph, job)
        elif self._editor_window is not None:
            self._editor_window.apply_mcp_job_for_graph(graph, job)


_PLUGIN = DslPlugin()


def initializeSDPlugin() -> None:
    _PLUGIN.initialize()


def uninitializeSDPlugin() -> None:
    _PLUGIN.uninitialize()
