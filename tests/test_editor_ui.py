"""Qt regression tests; run with Designer Python or a compatible PySide6 install."""

from contextlib import ExitStack
import gc
import html
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
DESIGNER = Path("C:/Program Files/Adobe/Adobe Substance 3D Designer")
_dll_directory = None
if sys.platform == "win32" and DESIGNER.is_dir():
    _dll_directory = os.add_dll_directory(str(DESIGNER))
    os.environ.setdefault("QT_QPA_PLATFORM_PLUGIN_PATH", str(DESIGNER / "plugins/platforms"))
os.environ.setdefault("QT_QPA_PLATFORM", "windows" if sys.platform == "win32" else "offscreen")

try:
    from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
    from PySide6.QtGui import QPainter, QPixmap
    from PySide6.QtWidgets import QApplication, QLabel, QStyle, QStyleOptionButton, QStyleOptionToolButton, QWidget
    from shiboken6 import isValid
except ImportError:
    QApplication = None


@unittest.skipIf(QApplication is None, "Requires PySide6 (available in Designer Python)")
class EditorUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        sys.path.insert(0, str(ROOT / "designer_plugin/DSL"))
        from DSL import editor
        cls.module = editor
        cls.restore_geometry = staticmethod(editor.DslEditorWindow._restore_geometry)
        cls.start_pos_input_probe = staticmethod(editor.DslEditorWindow._start_pos_input_probe)

    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        folder = self.stack.enter_context(tempfile.TemporaryDirectory())
        settings = QSettings(str(Path(folder) / "settings.ini"), QSettings.Format.IniFormat)
        settings.setValue("DslEditorWindow/language", "en")
        self.stack.enter_context(patch.object(self.module, "QSettings", return_value=settings))
        self.stack.enter_context(patch.object(self.module.AgentSettings, "load", return_value=("", "example-model", "", "high")))
        self.stack.enter_context(patch.object(self.module.AgentSettings, "load_auto_apply", return_value=True))
        self.reasoning_save = self.stack.enter_context(patch.object(self.module.AgentSettings, "save_reasoning_effort"))
        for method in ("_restore_geometry", "_restore_source", "_start_output_type_probe", "_start_pos_input_probe", "_sync_selected_node_source", "_run_live_diagnostics"):
            self.stack.enter_context(patch.object(self.module.DslEditorWindow, method))
        self.stack.enter_context(patch.object(self.module.DslEditorWindow, "_save_source", return_value=True))
        self.window = self.module.DslEditorWindow(None, object(), object())
        self.window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.window._context_popup.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.window._more_menu.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.window.resize(1200, 800)
        self.window.show()
        self.app.processEvents()
        self.reasoning_save.reset_mock()

    def tearDown(self):
        self.window._set_source_dirty(False)
        self.window.close()
        self.window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def test_agent_prompt_uses_compiler_limits_without_mcp_tools(self):
        window = self.window
        self.assertIsNone(window._mcp_controller)
        for mode in ("edit", "explain"):
            window._agent_mode.setCurrentIndex(window._agent_mode.findData(mode))
            system = window._agent_messages_for("说明当前能力")[0]["content"]
            self.assertIn('"max_graph_nodes": 4096', system)

    def test_can_open_agent_settings_and_send(self):
        window = self.window
        with patch.object(self.module, "_AgentSettingsDialog") as dialog:
            window._show_agent_settings()
            dialog.return_value.exec.assert_called_once()
        window._agent_input.setPlainText("Explain this source")
        with patch.object(window, "_send_agent_request") as send:
            window._send_agent_message()
            send.assert_called_once_with("Explain this source")
        self.assertEqual(window._agent_input.toPlainText(), "")

    def test_native_mismatch_blocks_open_before_graph_changes_and_explains_recovery(self):
        from DSL import plugin
        instance = plugin.DslPlugin()
        instance._api = Mock()
        instance._api.main_window.return_value = self.window
        instance._mcp_controller = Mock()
        diagnostic = {
            "code": "DSL9005",
            "message": "Native compiler and plugin versions do not match (plugin: 0.2.0; native: 0.1.3).",
            "suggestion": "Rebuild and restart Designer.",
        }
        for language in ("zh", "en"):
            with patch.object(plugin, "native_editor_startup_error", return_value=diagnostic), \
                 patch.object(plugin, "QSettings") as settings, \
                 patch.object(plugin, "QMessageBox") as messages:
                warning = messages.warning
                settings.return_value.value.return_value = language
                instance._open_editor(object())
                warning.assert_called_once()
                message = warning.call_args.args[2]
                self.assertIn("DSL9005", message)
                self.assertIn("0.2.0", message)
                self.assertIn("0.1.3", message)
                self.assertNotIn("scripts/", message)
                self.assertNotIn("source checkout", message)
                self.assertIn("完整插件包" if language == "zh" else "complete matching plugin package", message)
                self.assertIn("重启 Designer" if language == "zh" else "restart Designer", message)
        instance._api.ensure_editor_graph_key.assert_not_called()
        instance._mcp_controller.register_graph.assert_not_called()
        self.assertIsNone(instance._editor_window)
        self.assertEqual(instance._editors, {})

    def test_rebuilt_native_service_populates_symbols_during_editor_use(self):
        self.window._editor.setPlainText("float strength = 0.5;\nreturn strength;")
        self.assertEqual(self.window._editor.symbol_entries(), [("strength", "float", 1)])
        self.window._refresh_symbols()
        self.assertEqual(self.window._symbols_panel.topLevelItem(0).text(0), "strength")

    def test_agent_request_reaches_model_configuration(self):
        window = self.window
        with patch.object(window, "_compile_source"), patch.object(self.module, "AgentClient", side_effect=self.module.AgentError("Missing API settings")) as client:
            window._send_agent_request("Explain this source")
            client.assert_called_once()
        self.assertEqual(window._agent_status.text(), "Missing API settings")

    def test_menu_ownership_and_repeated_language_switch(self):
        window = self.window
        actions = (window._find_action, window._help_action, window._about_action, window._restore_button)
        for action in actions:
            self.assertIs(action.parent(), window)
        for _ in range(12):
            window._more_menu.popup(window.mapToGlobal(window.rect().center()))
            self.app.processEvents()
            window._more_menu.hide()
            gc.collect()
            window._toggle_language()
            self.assertTrue(all(isValid(action) for action in actions))
            text = self.module.TRANSLATIONS[window._language]
            self.assertEqual(window._find_action.text(), text["find_replace"])
            self.assertEqual(window._help_action.text(), text["help"])
            self.assertEqual(window._about_action.text(), text["about"])
            self.assertEqual(window._agent_mode.itemText(0), text["agent_mode_edit"])
            self.assertEqual(window._agent_reasoning_effort.itemText(3), text["reasoning_high"])
            self.assertEqual(window._expected_inputs_label.text(), text["expected_inputs"])
            self.assertEqual(len(window._more_menu.actions()), 6)
        self.reasoning_save.assert_not_called()
        # Even if a host clears menu entries, window-owned actions stay valid.
        window._more_menu.clear()
        self.app.processEvents()
        window._toggle_language()
        self.assertTrue(all(isValid(action) for action in actions))

    def test_about_shows_local_plugin_version_in_both_languages(self):
        for language in ("zh", "en"):
            dialog = self.module._AboutDialog(self.window, language)
            self.assertEqual(dialog._version.text(), self.module._plugin_version())
            self.assertEqual(dialog.windowTitle(), self.module.TRANSLATIONS[language]["about"])
            dialog.close()

    def test_switch_preserves_current_status_and_user_content(self):
        window = self.window
        window._last_compile_node_count = 6
        window._status.set_message("preview_success", nodes=9, output="result")
        window._agent_status.set_message("agent_updated")
        window._expected_output_types.set_message("expected_output_types_unavailable", reason="SDK failure")
        prompt = '<literal> Keep my words unchanged'
        row = window._append_agent_card("You", prompt, "user")
        window._append_agent_card("Agent validation", self.module.TRANSLATIONS["en"]["agent_candidate_valid"], "agent")
        window._agent_input.setPlainText("unsent draft")
        source = window._editor.toPlainText()
        history = list(window._agent_session_cards)
        window._toggle_language()
        self.app.processEvents()
        text = self.module.TRANSLATIONS["zh"]
        self.assertEqual(window._status.toolTip(), text["preview_success"].format(nodes=9, output="result"))
        self.assertEqual(window._agent_status.text(), text["agent_updated"])
        self.assertIn("SDK failure", window._expected_output_types.text())
        self.assertTrue(window._expected_output_types.text().startswith("预期输出"))
        self.assertEqual(row.findChild(QLabel, "agentMessageBody").text(), prompt)
        self.assertEqual(row.findChild(QLabel, "agentMessageRole").text(), "你")
        bodies = [label.text() for label in window._agent_messages_container.findChildren(QLabel, "agentMessageBody")]
        self.assertIn(text["agent_candidate_valid"], bodies)
        self.assertEqual(window._agent_input.toPlainText(), "unsent draft")
        self.assertEqual(window._editor.toPlainText(), source)
        self.assertEqual(window._agent_session_cards, history)

    def test_empty_identifier_function_graphs_keep_separate_tabs(self):
        class Graph:
            def __init__(self, handle):
                self.mHandle = handle

            def getIdentifier(self):
                return ""

        class Api:
            @staticmethod
            def graph_key(graph):
                return f"handle:{graph.mHandle}"

            @staticmethod
            def function_graph_pos_context(_graph):
                return False, ""

        window = self.window
        window._api = Api()
        first = Graph(101)
        second = Graph(202)
        window.add_graph_tab(first, select=False)
        window.add_graph_tab(second, select=False)

        keys = [window._graph_tabs.tabData(index) for index in range(window._graph_tabs.count())]
        self.assertIn("handle:101", keys)
        self.assertIn("handle:202", keys)
        self.assertNotEqual(keys.index("handle:101"), keys.index("handle:202"))

    def test_graph_wrappers_with_same_resource_key_keep_one_tab(self):
        class Graph:
            def __init__(self, handle):
                self.mHandle = handle

        class Api:
            @staticmethod
            def graph_key(_graph):
                # A graph-view lookup and a current-graph lookup may return
                # wrappers with different handles for the same resource URL.
                return "url:pkg://graph/function"

            @staticmethod
            def function_graph_pos_context(_graph):
                return False, ""

        window = self.window
        window._api = Api()
        window.add_graph_tab(Graph(101), select=False)
        window.add_graph_tab(Graph(202), select=False)
        self.assertEqual(
            sum(window._graph_tabs.tabData(index) == "url:pkg://graph/function" for index in range(window._graph_tabs.count())),
            1,
        )

    def test_same_owner_route_keeps_one_tab_for_distinct_wrappers(self):
        class Graph:
            def __init__(self, handle):
                self.mHandle = handle

        class Api:
            @staticmethod
            def graph_key(graph):
                return f"transient:{graph.mHandle}"

            @staticmethod
            def function_graph_pos_context(_graph):
                return False, ""

        window = self.window
        window._api = Api()
        window.add_graph_tab(Graph(101), select=False, tab_key="owner:pixel-node.perpixel")
        window.add_graph_tab(Graph(202), select=False, tab_key="owner:pixel-node.perpixel")
        self.assertEqual(
            sum(window._graph_tabs.tabData(index) == "owner:pixel-node.perpixel" for index in range(window._graph_tabs.count())),
            1,
        )

    def test_real_identity_registry_a_b_a_keeps_two_tabs_and_unsaved_drafts(self):
        from types import SimpleNamespace
        from tests.test_graph_identity import Graph, Frame
        from DSL.designer_api import DesignerApi

        window = self.window
        api = DesignerApi(SimpleNamespace(api=SimpleNamespace(SDGraphObjectFrame=Frame)), None, None)
        window._api = api
        first, second = [], []
        initial_count = window._graph_tabs.count()

        def click(state):
            wrapper = Graph(state)
            key = api.ensure_editor_graph_key(wrapper)
            window.add_graph_tab(wrapper, tab_key=key)
            self.assertIs(window._graph, wrapper)
            return key

        a = click(first)
        window._editor.setPlainText("return 0.25; // unsaved A")
        click(first)
        self.assertEqual(window._editor.toPlainText(), "return 0.25; // unsaved A")
        b = click(second)
        window._editor.setPlainText("return 0.75; // unsaved B")
        for _ in range(6):
            self.assertEqual(click(first), a)
            self.assertEqual(window._editor.toPlainText(), "return 0.25; // unsaved A")
            self.assertEqual(click(second), b)
            self.assertEqual(window._editor.toPlainText(), "return 0.75; // unsaved B")
        self.assertEqual(window._graph_tabs.count(), initial_count + 2)

    def test_host_label_refresh_never_changes_identity_or_increments_suffix_on_reopen(self):
        from types import SimpleNamespace
        window = self.window
        window._api = SimpleNamespace(function_graph_host_label=lambda graph: graph.label)
        first = SimpleNamespace(label="HSL>Hue")
        second = SimpleNamespace(label="HSL>Hue")
        window.add_graph_tab(first, select=False, tab_key="marker:a")
        window.add_graph_tab(second, select=False, tab_key="marker:b")
        index = window._graph_tabs.count() - 1
        second_label = f"HSL>Hue [{self.module.graph_tab_code('marker:b')}]"
        self.assertEqual(window._graph_tabs.tabText(index), second_label)
        for _ in range(3):
            window.add_graph_tab(second, select=False, tab_key="marker:b")
            self.assertEqual(window._graph_tabs.tabText(index), second_label)
        second.label = "Pixel processor"
        window.add_graph_tab(second, select=False, tab_key="marker:b")
        self.assertEqual(window._graph_tabs.tabText(index),
                         f"Pixel processor [{self.module.graph_tab_code('marker:b')}]")
        self.assertEqual(window._graph_tabs.tabData(index), "marker:b")

    def test_all_tabs_have_short_codes_and_close_button(self):
        window = self.window
        window.add_graph_tab(object(), select=False, tab_key="marker:a")
        window.add_graph_tab(object(), select=False, tab_key="marker:b")
        self.assertTrue(window._graph_tabs.tabsClosable())
        self.assertIsNotNone(window._graph_tabs.tabButton(0, self.module.QTabBar.ButtonPosition.RightSide))
        for index in range(window._graph_tabs.count()):
            key = window._graph_tabs.tabData(index)
            self.assertIn(f"[{self.module.graph_tab_code(key)}]", window._graph_tabs.tabText(index))
        self.assertNotEqual(window._graph_tabs.tabText(1), window._graph_tabs.tabText(2))

    def test_expected_inputs_are_read_only_host_results(self):
        from types import SimpleNamespace
        window = self.window
        window._api = SimpleNamespace(function_input_capabilities=lambda graph: (False, True))
        window._pos_probe_attempts = 0
        self.start_pos_input_probe(window)
        self.assertIsInstance(window._pos_input_status, QLabel)
        self.assertIsInstance(window._sampling_input_status, QLabel)
        self.assertIn("unavailable", window._pos_input_status.text())
        self.assertIn("available", window._sampling_input_status.text())

    def test_close_right_and_other_tabs_use_current_visual_order(self):
        window = self.window
        for key in ("marker:a", "marker:b", "marker:c"):
            window.add_graph_tab(object(), select=False, tab_key=key)
        window._close_graph_tabs(["marker:c", "marker:b"])
        self.assertEqual([window._graph_tabs.tabData(i) for i in range(window._graph_tabs.count())],
                         [window._active_graph_key, "marker:a"])
        window.add_graph_tab(object(), select=False, tab_key="marker:b")
        self.assertTrue(window._close_graph_tab_by_key("marker:a"))
        self.assertEqual(window._graph_tabs.count(), 2)
        self.assertNotIn("marker:a", window._tab_graphs)

    def test_tab_context_menu_offers_three_close_actions(self):
        window = self.window
        window.add_graph_tab(object(), select=False, tab_key="marker:a")
        window.add_graph_tab(object(), select=False, tab_key="marker:b")
        menu = window._graph_tab_menu(1)
        actions = menu.actions()
        self.assertEqual([action.text() for action in actions],
                         ["Close", "Close Other Tabs", "Close Tabs to the Right"])
        actions[2].trigger()
        self.assertNotIn("marker:b", window._tab_graphs)

    def test_close_dirty_tab_can_cancel_without_losing_draft(self):
        window = self.window
        original = window._active_graph_key
        window.add_graph_tab(object(), select=True, tab_key="marker:draft")
        window._editor.setPlainText("return 0.42; // unsaved")
        window._set_source_dirty(True)
        window.add_graph_tab(window._tab_graphs[original], select=True, tab_key=original)
        index = next(i for i in range(window._graph_tabs.count())
                     if window._graph_tabs.tabData(i) == "marker:draft")
        with patch.object(self.module.QMessageBox, "question",
                          return_value=self.module.QMessageBox.StandardButton.Cancel):
            self.assertFalse(window._close_graph_tab(index))
        self.assertIn("marker:draft", window._tab_graphs)
        self.assertEqual(window._active_graph_key, original)
        self.assertEqual(window._graph_runtime["marker:draft"]["source"], "return 0.42; // unsaved")

    def test_running_agent_blocks_tab_close(self):
        window = self.window
        window.add_graph_tab(object(), select=False, tab_key="marker:busy")
        window._agent_worker = object()
        try:
            self.assertFalse(window._close_graph_tab_by_key("marker:busy"))
            self.assertIn("marker:busy", window._tab_graphs)
        finally:
            window._agent_worker = None

    def test_agent_worker_and_pending_tool_job_both_prevent_tab_switch(self):
        window = self.window
        original = window._active_graph_key
        window.add_graph_tab(object(), select=False, tab_key="other-tab")
        for pending in (False, True):
            window._agent_worker = None if pending else object()
            window._agent_tool_pending = [({}, "job-a")] if pending else []
            try:
                window._graph_tabs.setCurrentIndex(window._graph_tabs.count() - 1)
                self.assertEqual(window._active_graph_key, original)
                self.assertEqual(window._graph_tabs.tabData(window._graph_tabs.currentIndex()), original)
            finally:
                window._agent_worker = None
                window._agent_tool_pending = []

    def test_held_candidate_is_scoped_to_tab_even_when_source_text_matches(self):
        window = self.window
        initial = window._graph_tabs.currentIndex()
        source = window._editor.toPlainText()
        window._agent_candidate_source = "return 0.75;"
        window._agent_candidate_base_source = source
        window._agent_diff = (source, "return 0.75;")
        window._agent_result_state = "validated"
        window.add_graph_tab(object(), select=True, tab_key="other-tab")
        window._editor.setPlainText(source)
        self.assertIsNone(window._agent_candidate_source)
        window._apply_agent_candidate()
        self.assertEqual(window._editor.toPlainText(), source)
        window._graph_tabs.setCurrentIndex(initial)
        self.assertEqual(window._agent_candidate_source, "return 0.75;")

    def test_builtin_agent_rejects_tool_calls_for_other_graph_ids(self):
        from unittest.mock import Mock
        window = self.window
        controller = Mock()
        window._mcp_controller = controller
        window._agent_target_key = window._active_graph_key
        window._agent_target_graph_id = "graph-a"
        for name in ("dsl_get_graph_context", "dsl_submit_and_compile", "dsl_get_graph_parameters", "dsl_create_graph_parameter"):
            result = window._execute_agent_tool(name, {"graph_id": "graph-b"})
            self.assertEqual(result["error"]["code"], "agent_target_mismatch")
        controller.submit.assert_not_called()
        controller.graph_context.assert_not_called()
        controller.graph_parameters.assert_not_called()
        controller.create_graph_parameter.assert_not_called()
        window._mcp_controller = None

    def test_agent_text_reply_does_not_overwrite_source_changed_during_request(self):
        window = self.window
        window._agent_target_key = window._active_graph_key
        window._agent_source_snapshot = "return 0.1;"
        window._editor.setPlainText("return 0.9; // user edit")
        with patch.object(self.module, "compile_source") as compile_call:
            window._finish_agent_request(window._agent_request_id, "```dsl\nreturn 0.2;\n```")
            compile_call.assert_not_called()
        self.assertEqual(window._editor.toPlainText(), "return 0.9; // user edit")

    def test_late_agent_completion_does_not_clear_new_worker(self):
        window = self.window
        worker = object()
        window._agent_worker = worker
        try:
            window._finish_agent_request(window._agent_request_id - 1, "old result")
            self.assertIs(window._agent_worker, worker)
        finally:
            window._agent_worker = None

    def test_agent_undo_survives_tab_round_trip_and_preserves_later_user_edits(self):
        window = self.window
        first_index = window._graph_tabs.currentIndex()
        window._editor.setPlainText("return 0.1;")
        window._agent_diff = ("return 0.1;", "return 0.2;")
        window._agent_candidate_base_source = "return 0.1;"
        window._agent_candidate_source = "return 0.2;"
        window._apply_agent_candidate()
        window.add_graph_tab(object(), select=True, tab_key="second")
        window._graph_tabs.setCurrentIndex(first_index)
        window._undo_agent_result()
        self.assertEqual(window._editor.toPlainText(), "return 0.1;")
        window._apply_agent_candidate()
        window._editor.setPlainText("return 0.9; // user edit")
        window._undo_agent_result()
        self.assertEqual(window._editor.toPlainText(), "return 0.9; // user edit")

    def test_manual_compile_stale_result_does_not_overwrite_an_inactive_draft(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        window = self.window
        graph = object()
        window._api = Mock()
        window._api.graph_key.return_value = "first"
        window._compile_source_snapshot = "return 0.1;"
        window._graph_runtime["first"] = {"source": "return 0.9; // edited", "dirty": True}
        window._complete_compile(SimpleNamespace(success=True, diagnostics=(), graph_ir={}), graph, "first")
        window._api.lower_graph_ir.assert_not_called()
        self.assertEqual(window._graph_runtime["first"]["source"], "return 0.9; // edited")
        self.assertTrue(window._graph_runtime["first"]["dirty"])

    def test_manual_agent_and_external_mcp_share_the_same_graph_busy_guard(self):
        from tests.test_mcp_bridge import _Api, _Graph, _Ui, _ImmediateScheduler
        from DSL.mcp_service import DslMcpController, source_revision
        from types import SimpleNamespace
        window = self.window
        graph = _Graph("a")
        window._api = _Api()
        window.add_graph_tab(graph, tab_key="a")
        window._editor.setPlainText("return 0.1;")
        controller = DslMcpController(window._api, _Ui(graph), _ImmediateScheduler(),
                                      source_for_graph=window.mcp_source_for_graph,
                                      on_result=window.apply_mcp_job_for_graph)
        window._mcp_controller = controller
        target = controller.register_graph(graph)
        with patch("DSL.mcp_service.threading.Thread"):
            window._compile()
            first_job = window._manual_job_id
            self.assertIsNotNone(first_job)
            self.assertEqual(controller.job(first_job)["origin"], "manual")
            window._agent_target_key = "a"
            window._agent_target_graph_id = target.graph_id
            window._agent_source_snapshot = "return 0.1;"
            body = dict(graph_id=target.graph_id, source="return 0.2;",
                        expected_revision=source_revision("return 0.1;"), request_id="agent-busy")
            self.assertEqual(window._execute_agent_tool("dsl_submit_and_compile", body)["error"]["code"], "graph_busy")
            self.assertEqual(window._agent_tool_submit_count, 0)
            with self.assertRaises(Exception) as caught:
                controller.submit(**{**body, "request_id": "mcp-busy"})
            self.assertEqual(caught.exception.code, "graph_busy")
        controller._finish_compile(first_job, SimpleNamespace(success=True, diagnostics=(), graph_ir={"nodes": []}))
        self.assertEqual(controller.job(first_job)["state"], "succeeded")
        self.assertEqual(graph.source, "return 0.1;")
        window._manual_job_id = None
        window._mcp_controller = None

    def test_invalid_target_disables_writes_but_retains_draft(self):
        from types import SimpleNamespace
        window = self.window
        window._editor.setPlainText("return 0.9; // keep this draft")
        window._api = SimpleNamespace(graph_health=lambda graph, key: {"available": False, "reason": "工程已关闭"})
        self.assertFalse(window._check_target_health())
        self.assertFalse(window._compile_button.isEnabled())
        window._compile()
        self.assertEqual(window._editor.toPlainText(), "return 0.9; // keep this draft")
        self.assertIn("Unavailable target", window._agent_target_label.text())

    def test_more_menu_retains_user_actions_in_both_languages(self):
        for language in ("zh", "en"):
            self.window._language = language
            self.window._apply_language()
            translations = self.module.TRANSLATIONS[language]
            labels = [action.text() for action in self.window._more_menu.actions() if not action.isSeparator()]
            self.assertEqual(labels, [translations[key] for key in (
                "find_replace", "restore", "mcp_configuration", "help", "about",
            )])

    def test_mcp_copied_text_contains_only_connection_details(self):
        import json
        info = {
            "public_url": "http://127.0.0.1:18766/mcp",
            "token": "test-token",
            "bridge_url": "http://127.0.0.1:18766",
        }
        config = json.loads(self.module.mcp_connection_config(info))
        self.assertEqual(config, {
            "transport": "streamable-http",
            "url": "http://127.0.0.1:18766/mcp",
            "headers": {"Authorization": "Bearer test-token"},
        })
        prompt = self.module.mcp_connection_prompt(info)
        self.assertIn("http://127.0.0.1:18766/mcp", prompt)
        self.assertIn("Bearer test-token", prompt)
        self.assertIn("list its tools", prompt)
        self.assertTrue(prompt.isascii())
        for forbidden in ("bridge", "graph_id", "grayscale_noise", "wood", "dsl_validate_source"):
            self.assertNotIn(forbidden, prompt.lower())

    def test_mcp_dialog_hides_legacy_bridge_and_copies_connection_prompt(self):
        window = self.window
        window._mcp_connection_info = {
            "public_url": "http://127.0.0.1:18766/mcp",
            "token": "test-token",
            "bridge_url": "http://127.0.0.1:18766",
        }
        captured = {}

        def inspect_dialog(dialog):
            labels = [label.text() for label in dialog.findChildren(QLabel)]
            self.assertNotIn("Bridge URL", labels)
            self.assertNotIn("内部桥地址", labels)
            self.assertNotIn("tools/dsl_mcp", " ".join(labels))
            self.assertNotIn("stdio", " ".join(labels))
            buttons = dialog.findChildren(self.module.QPushButton)
            copy_prompt = next(button for button in buttons if "Agent" in button.text())
            copy_prompt.click()
            captured["prompt"] = QApplication.clipboard().text()

        for language in ("zh", "en"):
            window._language = language
            with patch.object(self.module.QDialog, "exec", inspect_dialog):
                window._show_mcp_dialog()
        self.assertEqual(captured["prompt"], self.module.mcp_connection_prompt(window._mcp_connection_info))

    def test_generating_and_error_status_survive_language_change(self):
        window = self.window
        for key in ("compiling", "cancelled", "saved", "compile_success"):
            window._status.set_message(key, nodes=6)
            window._toggle_language()
            self.assertEqual(window._status.toolTip(), self.module.TRANSLATIONS[window._language][key].format(nodes=6))
        window._agent_status.set_message("agent_generating")
        window._agent_worker = object()
        try:
            window._toggle_language()
            self.assertEqual(window._agent_status.text(), self.module.TRANSLATIONS[window._language]["agent_generating"])
        finally:
            window._agent_worker = None
        window._status.setText("Raw SDK error 123")
        window._toggle_language()
        self.assertEqual(window._status.toolTip(), "Raw SDK error 123")

    def test_panels_and_minimum_window_layout(self):
        window = self.window
        window._symbols_toggle.setChecked(True)
        window._set_agent_visible(True)
        self.app.processEvents()
        self.assertTrue(window._symbols_container.isVisible())
        self.assertTrue(window._agent_panel.isVisible())
        window.resize(760, 520)
        self.app.processEvents()
        self.assertFalse(window._symbols_container.isVisible())
        self.assertTrue(window._agent_panel.isVisible())
        self.assertLessEqual(window.minimumSizeHint().width(), 760)
        window._symbols_toggle.setChecked(True)
        self.assertTrue(window._symbols_container.isVisible())
        self.assertFalse(window._agent_panel.isVisible())
        window._symbols_close.click()
        self.assertFalse(window._symbols_container.isVisible())
        window._show_context_popup()
        self.app.processEvents()
        self.assertTrue(window._context_popup.isVisible())
        window._context_popup.hide()

    def test_symbols_columns_and_jump(self):
        entries = [("color_a", "float4", 3), ("result", "float4", 5)]
        with patch.object(self.window._editor, "symbol_entries", return_value=entries):
            self.window._refresh_symbols()
        panel = self.window._symbols_panel
        self.assertEqual(panel.topLevelItemCount(), 2)
        item = panel.topLevelItem(1)
        self.assertEqual([item.text(i) for i in range(3)], ["result", "float4", "5"])
        with patch.object(self.window._editor, "go_to_diagnostic") as jump:
            self.window._activate_symbol(item)
            jump.assert_called_once_with({"line": 5, "column": 1})

    def test_translation_keys_and_font_zoom_metrics(self):
        self.assertEqual(set(self.module.TRANSLATIONS["en"]), set(self.module.TRANSLATIONS["zh"]))
        editor = self.window._editor
        font = editor.font()
        font.setPointSizeF(16)
        editor.setFont(font)
        self.assertAlmostEqual(editor.tabStopDistance(), editor.fontMetrics().horizontalAdvance(" ") * 4)

    def test_help_renders_function_examples_syntax_and_example_library(self):
        self.window._language = "zh"
        functions_html = self.window._help_section_html(3, "")
        for item in self.module.EDITOR_FUNCTIONS:
            self.assertIn(f"<code>{item.name}</code>", functions_html)
            self.assertIn(html.escape(item.example), functions_html)

        syntax_html = self.window._help_section_html(2, "")
        self.assertIn("命名变量与控制流", syntax_html)
        self.assertIn("宿主输入能力", syntax_html)
        self.assertIn("FX-Map 内部", syntax_html)
        self.assertIn("Value processor", syntax_html)
        self.assertIn("<table", syntax_html)
        self.assertIn("采样端口与可调参数注释", syntax_html)
        for name in ("set", "isdefined", "sequence", "while"):
            self.assertIn(f"<code>{name}", syntax_html)

        for name in ("set_value", "isdefined", "sequence", "while_loop"):
            example_html = self.window._help_section_html(5, name)
            self.assertIn(html.escape(self.module.HELP_EXAMPLES[name]), example_html)

    def test_agent_code_block_fits_lines_after_styling(self):
        self.window._set_agent_visible(True)
        source = "\n".join('float4 color = sample_color(uv, 0, 0); // long line ' + 'x' * 60 for _ in range(9))
        row = self.window._append_agent_card("Agent", f"```dsl\n{source}\n```", "agent")
        self.app.processEvents()
        code = row.findChild(self.module.DslCodeEditor, "agentDslCode")
        self.assertEqual(code.toPlainText(), source)
        self.assertEqual(code.verticalScrollBar().maximum(), 0)
        self.assertGreater(code.horizontalScrollBar().maximum(), 0)

    def test_existing_notices_and_result_actions_retranslate(self):
        window = self.window
        window._set_agent_visible(True)
        window._agent_diff = ("", window._editor.toPlainText())
        window._agent_result_state = "applied"
        window._refresh_agent_result_card()
        for language in ("en", "zh"):
            notice = self.module.TRANSLATIONS[language]["agent_assumptions_missing"] + "\nMissing slots: 0, 1"
            window._append_agent_card("Agent validation", notice, "error", persist=False)
        for language in ("zh", "en"):
            window._language = language
            window._apply_language()
            text = self.module.TRANSLATIONS[language]
            self.assertEqual(window._agent_result_detail.text(), text["agent_result_applied"])
            self.assertEqual(window._agent_compile_button.text(), text["agent_compile"])
            self.assertEqual(window._agent_undo_button.text(), text["agent_undo"])
            for label in window._agent_messages_container.findChildren(QLabel, "agentMessageBody"):
                self.assertEqual(label.text(), text["agent_assumptions_missing"] + "\n" + text["missing_slots"].format(slots="0, 1"))

    def test_designer_theme_compatibility(self):
        style_path = DESIGNER / "resources/style/style.qss"
        if not style_path.is_file():
            self.skipTest("Designer host stylesheet is not installed")
        old_style = self.app.styleSheet()
        try:
            self.app.setStyleSheet(style_path.read_text(encoding="utf-8"))
            self.window._set_agent_visible(True)
            self.window.resize(760, 520)
            self.app.processEvents()
            self.assertLessEqual(self.window.minimumSizeHint().width(), 760)
            self.assertGreaterEqual(self.window._agent_send_button.height(), 24)
            self.window._toggle_language()
            self.assertEqual(self.window._find_action.text(), self.module.TRANSLATIONS[self.window._language]["find_replace"])
        finally:
            self.app.setStyleSheet(old_style)

    def test_compact_toolbar_and_exact_button_state_colors(self):
        self.assertEqual(self.window._toolbar_container.height(), 26)
        self.assertEqual(self.window._compile_button.height(), 24)
        for kind, button in (("tool", self.window._symbols_toggle), ("push", self.window._compile_button)):
            for checked, hovered, color in ((False, False, "#262626"), (False, True, "#2d2d2d"), (True, False, "#404040"), (True, True, "#4d4d4d")):
                option = QStyleOptionToolButton() if kind == "tool" else QStyleOptionButton()
                option.initFrom(button)
                option.state = QStyle.StateFlag.State_Enabled
                option.state |= QStyle.StateFlag.State_On if checked else QStyle.StateFlag.State_Off
                if hovered:
                    option.state |= QStyle.StateFlag.State_MouseOver
                pixmap = QPixmap(button.size())
                pixmap.fill()
                painter = QPainter(pixmap)
                if kind == "tool":
                    button.style().drawComplexControl(QStyle.ComplexControl.CC_ToolButton, option, painter, button)
                else:
                    button.style().drawControl(QStyle.ControlElement.CE_PushButton, option, painter, button)
                painter.end()
                self.assertEqual(pixmap.toImage().pixelColor(4, 4).name(), color, (kind, checked, hovered))

    def test_panel_and_popup_surface_colors(self):
        window = self.window
        window._set_agent_visible(True)
        window._show_context_popup()
        self.app.processEvents()
        for widget in (window._agent_panel, window._context_popup):
            image = widget.grab().toImage()
            self.assertEqual(image.pixelColor(4, image.height() - 5).name(), "#333333")
        header = window._agent_panel.findChild(QWidget, "panelHeader")
        self.assertEqual(header.grab().toImage().pixelColor(3, 3).name(), "#2b2b2b")
        handle = window._editor_agent_splitter.handle(1)
        # Qt extends the invisible drag target around a one-pixel divider.
        divider = handle.grab().toImage()
        self.assertEqual(divider.pixelColor(divider.width() // 2, 4).name(), "#202020")
        window._context_popup.hide()

    def test_legacy_layout_cannot_restore_thick_dividers(self):
        window = self.window
        settings = self.module.QSettings()
        settings.beginGroup(self.module._SETTINGS_GROUP)
        for splitter, key in ((window._workspace_splitter, self.module._SYMBOLS_SPLITTER_KEY), (window._editor_agent_splitter, self.module._AGENT_SPLITTER_KEY)):
            splitter.setHandleWidth(5)
            settings.setValue(key, splitter.saveState())
        settings.endGroup()
        self.restore_geometry(window)
        self.assertEqual(window._workspace_splitter.handleWidth(), 1)
        self.assertEqual(window._editor_agent_splitter.handleWidth(), 1)


if __name__ == "__main__":
    unittest.main()
