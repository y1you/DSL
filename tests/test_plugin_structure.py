"""Host-side scaffold checks; Designer integration requires a Designer install."""

from __future__ import annotations

import json
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "designer_plugin" / "DSL"
PACKAGE = PLUGIN / "DSL"


class PluginStructureTests(unittest.TestCase):
    def test_manifest_declares_plugin_identity(self) -> None:
        manifest = json.loads((PLUGIN / "pluginInfo.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["metadata_format_version"], "1")
        self.assertEqual(manifest["name"], "DSL Function Graph Editor")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+(?:\.[0-9a-f]{7,40})?$")
        self.assertEqual(manifest["min_designer_version"], "16.0.3")

    def test_plugin_entry_exposes_designer_lifecycle_functions(self) -> None:
        entry = (PACKAGE / "__init__.py").read_text(encoding="utf-8")
        self.assertIn("initializeSDPlugin", entry)
        self.assertIn("uninitializeSDPlugin", entry)

    def test_python_adapter_contains_no_compiler_implementation(self) -> None:
        adapter = (PACKAGE / "compiler.py").read_text(encoding="utf-8")
        self.assertIn('import_module("dsl_compiler")', adapter)
        self.assertIn("native_integrity_error", adapter)
        self.assertIn('"DSL9004"', adapter)
        self.assertIn('"DSL9006"', adapter)
        self.assertNotIn("eval(", adapter)
        self.assertNotIn("exec(", adapter)

    def test_editor_declares_core_ide_components(self) -> None:
        editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("class DslCodeEditor", editor)
        self.assertIn("class DslSyntaxHighlighter", editor)
        self.assertIn("line_number_area", editor)
        self.assertIn("_insert_indented_newline", editor)
        self.assertIn("_bracket_selections", editor)

    def test_editor_exposes_find_and_replace_actions(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("_find_next", editor)
        self.assertIn("_replace_current", editor)
        self.assertIn("_replace_all", editor)
        self.assertIn('QKeySequence("Ctrl+F")', editor)
        self.assertIn('QKeySequence("Ctrl+H")', editor)
        self.assertIn("_set_find_bar_visible", editor)
        self.assertIn("_find_bar.setVisible(False)", editor)

    def test_editor_exposes_diagnostic_navigation(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("_diagnostics_panel", editor)
        self.assertIn("_activate_diagnostic", editor)
        self.assertIn("set_diagnostics", code_editor)
        self.assertIn("go_to_diagnostic", code_editor)

    def test_editor_surfaces_designer_lowering_errors_as_diagnostics(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        lowering = (PACKAGE / "lowering.py").read_text(encoding="utf-8")
        self.assertIn('"severity": "Error"', editor)
        self.assertIn("getattr(error, \"code\", \"DSL3001\")", editor)
        self.assertIn("class GraphLoweringError", lowering)
        self.assertIn("except BaseException as error", editor)
        self.assertIn("Compiler returned an invalid response", editor)

    def test_editor_exposes_non_mutating_graph_preview(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("def _preview_graph", editor)
        self.assertIn("No graph changes made.", editor)
        self.assertIn("len(graph_ir.get(\"nodes\", ()))", editor)

    def test_editor_exposes_safe_restore_without_results_panel(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertNotIn("_results_panel", editor)
        self.assertNotIn("def _refresh_results_panel", editor)
        self.assertIn("def _restore_last_successful_source", editor)
        self.assertIn("QMessageBox.question", editor)
        self.assertIn("Restore successful", editor)

    def test_editor_exposes_source_formatting(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("from .formatter import format_source", editor)
        self.assertIn("def _format_source", editor)
        self.assertIn('QKeySequence("Ctrl+Shift+I")', editor)

    def test_editor_persists_window_geometry(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("QSettings", editor)
        self.assertIn("def closeEvent", editor)
        self.assertIn("saveGeometry", editor)
        self.assertIn("restoreGeometry", editor)

    def test_designer_api_exposes_graph_source_persistence(self) -> None:
        api = (PACKAGE / "designer_api.py").read_text(encoding="utf-8")
        storage = (PACKAGE / "source_storage.py").read_text(encoding="utf-8")
        self.assertIn("load_graph_source", api)
        self.assertIn("save_graph_source", api)
        self.assertIn("SDGraphObjectFrame.sNew", storage)
        self.assertIn("DSL Source (managed)", storage)
        self.assertIn("deleteGraphObject", storage)
        self.assertIn("_managed_frames", storage)

    def test_designer_api_exposes_non_mutating_compatibility_probe(self) -> None:
        api = (PACKAGE / "designer_api.py").read_text(encoding="utf-8")
        plugin = (PACKAGE / "plugin.py").read_text(encoding="utf-8")
        self.assertIn("def compatibility_report", api)
        self.assertIn("def compatibility_diagnostics", api)
        self.assertIn("compatibility_diagnostics", plugin)
        self.assertIn('if not self._api.compatibility_report()["compatible"]', plugin)

    def test_designer_api_labels_graph_kinds_without_mutation(self) -> None:
        api = (PACKAGE / "designer_api.py").read_text(encoding="utf-8")
        self.assertIn("def graph_type_label", api)
        self.assertIn("host unavailable via SDK", api)
        self.assertIn("Function Graph", api)

    def test_node_markers_use_the_sgid_annotation_channel(self) -> None:
        lowering = (PACKAGE / "lowering.py").read_text(encoding="utf-8")
        api = (PACKAGE / "designer_api.py").read_text(encoding="utf-8")
        self.assertIn('_MARKER_ANNOTATION = "SGID"', lowering)
        self.assertIn("setAnnotationPropertyValueFromId", lowering)
        self.assertIn("neither its identifier nor an ownership marker", lowering)
        self.assertIn("getAnnotationPropertyValueFromId", api)
        self.assertIn('"SGID"', api)

    def test_editor_exposes_manual_graph_source_save(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn('QKeySequence("Ctrl+S")', editor)
        self.assertIn("Saved DSL source to this function graph.", editor)
        self.assertIn("_on_source_modified", editor)
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("toggle_current_fold", code_editor)
        self.assertIn("block_at_line_number_y", code_editor)
        self.assertIn("mousePressEvent", code_editor)

    def test_editor_exposes_line_editing_commands(self) -> None:
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("toggle_line_comment", code_editor)
        self.assertIn("duplicate_current_line", code_editor)
        self.assertIn("move_current_line", code_editor)

    def test_editor_exposes_diagnostic_summary(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("_diagnostics_summary", editor)
        self.assertIn("Diagnostics:", editor)

    def test_editor_exposes_live_diagnostics_and_log_controls(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("QTimer", editor)
        self.assertIn("_run_live_diagnostics", editor)
        self.assertIn("_append_log", editor)
        self.assertIn("Errors only", editor)
        self.assertIn("_change_editor_zoom", editor)

    def test_editor_arranges_status_and_agent_cards_for_high_frequency_work(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn("status_top = QHBoxLayout(status_bar)", editor)
        self.assertIn("status_top.addWidget(self._status, stretch=1)", editor)
        self.assertIn("expected_context.addWidget(self._expected_output_types", editor)
        self.assertIn("self._context_popup = QFrame(self, Qt.WindowType.Popup)", editor)
        self.assertIn("diagnostics_status.addWidget(self._cursor_status)", editor)
        self.assertIn("diagnostics_status.addWidget(self._diagnostics_summary)", editor)
        self.assertIn("diagnostics_status.addWidget(self._log_toggle)", editor)
        self.assertIn("expected_inputs.addWidget(self._pos_input_status)", editor)
        self.assertIn("expected_inputs.addWidget(self._sampling_input_status)", editor)
        self.assertIn('setObjectName("agentResultCard")', editor)
        self.assertIn('setObjectName("agentInputContainer")', editor)
        self.assertIn('setObjectName("agentTokenEstimate")', editor)
        self.assertIn("def _refresh_agent_token_estimate", editor)
        self.assertIn("def _refresh_agent_result_card", editor)
        self.assertIn("def _undo_agent_result", editor)
        self.assertIn("def _scroll_agent_messages_to_bottom", editor)
        self.assertIn("QScrollArea", editor)
        self.assertIn("def _split_agent_code_block", editor)
        self.assertIn("def _replace_agent_pending_card", editor)
        self.assertIn("popup_layout = QVBoxLayout(self._context_popup)", editor)
        self.assertIn("expectedInputsLabel", editor)
        self.assertNotIn("self._log_toggle.setChecked(True)", editor)
        self.assertIn("def _show_agent_reasoning_card", editor)
        self.assertIn("def _finish_agent_reasoning_card", editor)
        self.assertIn("response_index = self._agent_messages_layout.indexOf(self._agent_pending_card)", editor)
        self.assertIn('"Agent validation", TRANSLATIONS[self._language]["agent_no_source"]', editor)
        self.assertNotIn('self._log_toggle.setChecked(True)', editor)
        self.assertIn("agent_generating_card", editor)
        self.assertIn("agent_result_stale", editor)
        self.assertIn("agent_new_chat_message", editor)

    def test_editor_exposes_streaming_agent_without_designer_mutation(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        client = (PACKAGE / "agent_client.py").read_text(encoding="utf-8")
        self.assertIn("class _AgentWorker", editor)
        self.assertIn("def _test_connection", editor)
        self.assertIn("def _get_models_list", editor)
        self.assertIn("self._model.setEditable(True)", editor)
        self.assertIn("def _agent_messages_for", editor)
        self.assertIn("self._editor.toPlainText()", editor)
        self.assertIn("self._compile_source()", editor)
        self.assertIn("extract_dsl_source", editor)
        self.assertIn("cursor.beginEditBlock()", editor)
        self.assertIn('QKeySequence("Ctrl+Shift+Return")', editor)
        self.assertIn('"stream": True', client)
        self.assertIn("CryptProtectData", client)
        self.assertIn("completion marker", client)
        self.assertIn("def list_models", client)
        self.assertIn("reasoning_content", client)
        self.assertNotIn("self._agent_graph_context", editor)
        self.assertNotIn("_agent_context_summary", editor)
        self.assertNotIn("self._output_type_status", editor)
        self.assertNotIn("self._agent_output_types", editor)
        self.assertNotIn('"agent_output_types"', editor)
        self.assertIn("self._start_output_type_probe()", editor)
        self.assertIn("def _run_output_type_probe_step", editor)
        self.assertIn("while self._output_probe_active", editor)
        self.assertNotIn('self._append_log("Output type probe:', editor)
        self.assertIn("self._expected_output_types = TranslatedLabel(TRANSLATIONS, self._language)", editor)
        self.assertIn("expectedOutputTypes", editor)
        self.assertIn("posInputStatus", editor)
        self.assertIn("samplingInputStatus", editor)
        self.assertNotIn("def _toggle_pos_availability", editor)
        self.assertNotIn("def _toggle_sampling_availability", editor)
        self.assertIn("self._pos_input_status = QLabel()", editor)
        self.assertIn("self._sampling_input_status = QLabel()", editor)
        self.assertIn("Sampling nodes: {'available' if sampling_available else 'unavailable'}", editor)
        self.assertNotIn("Mark $pos available", editor)
        self.assertNotIn("Mark $pos unavailable", editor)
        self.assertIn("def _start_pos_input_probe", editor)
        self.assertIn('"expected_output_types"', editor)
        designer_api = (PACKAGE / "designer_api.py").read_text(encoding="utf-8")
        self.assertIn("def allowed_output_types", designer_api)
        self.assertIn("def begin_output_type_probe", designer_api)
        self.assertIn("def create_output_type_probe_node", designer_api)
        self.assertIn("def set_output_type_probe_node", designer_api)
        self.assertIn("def output_type_probe_succeeded", designer_api)
        self.assertIn("def function_graph_pos_context", designer_api)
        self.assertIn("def function_input_capabilities", designer_api)
        self.assertIn("def sampling_available_for_host", designer_api)
        self.assertIn("def _same_graph", designer_api)
        self.assertIn("str(candidate.getIdentifier()) == marker_id", designer_api)
        self.assertIn("direct match={direct_match}; marker found={marker_found}", designer_api)
        self.assertIn("marker found={marker_found}", designer_api)
        self.assertIn("target graph nodes:", designer_api)
        self.assertIn("property path {self._host_path(path)}", designer_api)
        self.assertIn("def inspect_property_graph", designer_api)
        self.assertIn("sbs::compositing::fxmaps.", designer_api)
        self.assertIn("def _host_path", designer_api)
        self.assertIn('("Input", "Output", "Annotation")', designer_api)
        self.assertIn('("string", "const_string")', designer_api)
        self.assertIn('("string", "const_string")', designer_api)
        self.assertIn("def restore_output_type_probe", designer_api)
        self.assertIn("def _output_node", designer_api)
        self.assertIn("getOutputNodes", designer_api)
        self.assertIn("graph.setOutputNode(node, True)", designer_api)
        self.assertIn("graph.setOutputNode(previous_output, True)", designer_api)
        self.assertIn("allowed.append(type_name)", designer_api)
        self.assertIn("QSplitter", editor)
        self.assertIn("_editor_agent_splitter.saveState()", editor)
        self.assertNotIn("self._agent_context_summary", editor)
        self.assertNotIn("self._agent_context_toggle", editor)
        self.assertIn("_new_agent_chat", editor)
        self.assertIn("_AGENT_HISTORY_LIMIT = 6", editor)
        self.assertIn("_AgentDiffDialog", editor)
        self.assertIn("difflib.SequenceMatcher", editor)
        self.assertIn("class _DiffCodeEditor", editor)
        self.assertIn("set_diff(self, before: str, after: str)", editor)
        self.assertIn("FullWidthSelection", editor)
        self.assertIn("class _AgentDiffDialog", editor)
        self.assertIn("agentMessageRow", editor)
        self.assertIn("self._agent_reasoning += chunk", editor)
        self.assertIn("setFixedHeight", editor)
        self.assertIn("_agent_follow_latest", editor)
        self.assertIn("self._agent_reasoning_render_timer.setInterval(500)", editor)
        self.assertIn("_agent_programmatic_scroll", editor)
        self.assertIn("sliderPressed.connect(self._stop_following_agent_messages)", editor)
        self.assertIn("valueChanged.connect(self._update_agent_follow_state)", editor)
        self.assertIn("self.setStyleSheet(editor_style())", editor)
        self.assertIn("self._agent_panel.setObjectName(\"agentPanel\")", editor)
        self.assertIn('self._agent_input_container.setObjectName("agentInputContainer")', editor)
        self.assertNotIn("_MAX_AGENT_REASONING_CHARS", editor)
        self.assertNotIn("_MAX_AGENT_REASONING_LINES", editor)
        self.assertNotIn("_start_next_agent_reasoning_stage", editor)
        self.assertNotIn("_agent_reasoning_stage", editor)
        self.assertNotIn("setMaximumHeight(220)", editor)
        self.assertIn("QTextEdit.ExtraSelection", editor)
        self.assertIn("def _append_agent_card", editor)
        self.assertIn('setObjectName("agentMessageCard")', editor)
        self.assertIn("candidate_response = compile_source(source, context={})", editor)
        self.assertIn("agent_candidate_invalid", editor)
        self.assertIn("agent_candidate_valid", editor)
        self.assertIn("source.strip() == before.strip()", editor)
        self.assertIn("_agent_retry_count < 3", editor)
        self.assertIn("Compiler diagnostics:", editor)
        self.assertIn("def _agent_contract", editor)
        self.assertIn("language_metadata() or {}", editor)
        self.assertIn("_MAX_AGENT_HISTORY_CHARS", editor)
        self.assertIn("_MAX_AGENT_DIAGNOSTICS_CHARS", editor)
        self.assertNotIn("_MAX_AGENT_REASONING_LINES", editor)
        self.assertNotIn("_MAX_DSL_SOURCE_BYTES", client)
        self.assertIn("if self._agent_cancelled or request_id != self._agent_request_id", editor)
        self.assertIn("self._agent_worker.cancel()", editor)
        self.assertIn("self._agent_mode = QComboBox()", editor)
        self.assertIn("Explain mode: answer the user's question concisely", editor)
        self.assertIn("_copy_agent_repair_prompt", editor)
        self.assertIn("builtin_signatures", editor)
        self.assertIn("sample_input_annotation_issues", editor)
        self.assertIn("texture_slot_assumption_line", editor)
        self.assertIn("Existing Agent texture-slot mapping", editor)
        self.assertIn("Preserve and update these comments when revising source", editor)
        self.assertIn("// Agent texture slots:", client)
        self.assertIn("_agent_auto_apply = QCheckBox()", editor)
        self.assertIn("_apply_agent_candidate", editor)
        self.assertIn("_agent_session_for_storage", editor)
        self.assertIn("agent_session=self._agent_session_for_storage()", editor)
        self.assertIn("agent_history=self._agent_history", editor)
        self.assertIn("persist=False", editor)
        storage = (PACKAGE / "source_storage.py").read_text(encoding="utf-8")
        self.assertIn("native_decode_persisted_state", storage)
        self.assertNotIn('agent_session = payload.get("agent_session")', storage)
        self.assertNotIn('agent_history = payload.get("agent_history")', storage)
        self.assertIn("_record_agent_event", editor)
        self.assertIn("Never substitute unchanged source for an unimplemented request", editor)
        self.assertIn("_agent_stop_delay.setInterval(500)", editor)
        self.assertIn('"reasoning_effort"', client)
        self.assertIn("_agent_reasoning_effort = QComboBox()", editor)
        self.assertIn("and self._agent_reasoning_effort.currentData()", editor)
        self.assertIn("MouseButtonDblClick", editor)
        self.assertIn("force=True", editor)
        self.assertIn("You edit Substance Designer DSL, not HLSL", editor)
        self.assertIn("Only call the built-ins listed in Compiler metadata", editor)
        self.assertIn("All other calls, including HLSL intrinsics, are invalid", editor)
        self.assertIn("State and control-flow rules", editor)
        self.assertIn('set(value, "name") stores and returns a named context value', editor)
        self.assertIn("Use these built-ins instead of inventing assignment statements", editor)
        self.assertIn("compiler-expanded into arithmetic", editor)
        self.assertIn("Do not invent or request a functions.sbs composite node", editor)
        self.assertIn('f"Expected output:', editor)
        self.assertIn('f"$pos input:', editor)
        self.assertIn('f"Sampling nodes:', editor)
        self.assertIn("the current source is an implementation to improve", editor)
        self.assertIn("decompose the operation into valid samples, constructors", editor)
        self.assertIn("Never substitute unchanged source for an unimplemented request", editor)
        self.assertIn("floatN * float and float * floatN", editor)
        self.assertNotIn("DesignerApi", client)
        self.assertNotIn("self._agent_fix_button", editor)
        self.assertNotIn("self._agent_optimize_button", editor)

    def test_editor_exposes_help_examples_and_plugin_icons(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        help_content = (PACKAGE / "help_content.py").read_text(encoding="utf-8")
        self.assertIn("def _show_help", editor)
        self.assertIn("HELP_EXAMPLES", editor)
        self.assertIn("def _help_section_html", editor)
        self.assertIn("Plugin capabilities", editor)
        self.assertIn("Agent provides Edit and Explain modes", editor)
        self.assertIn("Agent 提供编辑和解释两种模式", editor)
        self.assertIn("Editor-supported functions", editor)
        self.assertIn("Syntax reference", editor)
        self.assertIn("float3x3", editor)
        self.assertIn("DESIGNER_VARIABLE_HELP", editor)
        self.assertIn("input_index", editor)
        self.assertIn("floatN * float", editor)
        self.assertIn("字面量与注释", editor)
        self.assertIn("Statement-level", editor)
        self.assertNotIn("Function usage examples", editor)
        self.assertNotIn("函数示例", editor)
        self.assertIn("Example library", editor)
        self.assertNotIn("def _show_examples", editor)
        self.assertNotIn("self._examples_button", editor)
        self.assertIn("from .help_content import (", editor)
        self.assertIn("EDITOR_FUNCTIONS,", editor)
        self.assertIn("EDITOR_FUNCTIONS", help_content)
        self.assertIn("code(item.example)", editor)
        self.assertIn("load_examples", help_content)
        self.assertTrue((PACKAGE / "examples" / "sample_color.dsl").is_file())
        self.assertTrue((PACKAGE / "examples" / "invalid_output.dsl").is_file())
        source_examples = {path.name for path in (ROOT / "examples").glob("*.dsl")}
        packaged_examples = {path.name for path in (PACKAGE / "examples").glob("*.dsl")}
        self.assertEqual(packaged_examples, source_examples)
        self.assertIn('"symbols": "变量"', editor)
        self.assertNotIn("self._results_toggle", editor)
        self.assertNotIn("def _set_results_visible", editor)

    def test_help_metadata_covers_compiler_public_functions_and_variables(self) -> None:
        help_content = (PACKAGE / "help_content.py").read_text(encoding="utf-8")
        compiler = (ROOT / "native" / "dsl_compiler" / "src" / "language_service.rs").read_text(encoding="utf-8")
        public_names: set[str] = set()
        for constant in ("BUILTINS", "CONVERSION_BUILTINS"):
            block = re.search(
                rf"pub const {constant}:.*?= \[(.*?)\];",
                compiler,
                re.DOTALL,
            )
            self.assertIsNotNone(block, constant)
            assert block is not None
            public_names.update(re.findall(r'"([a-z][a-z0-9_]*)"', block.group(1)))
        documented_names = set(re.findall(r'EditorFunctionHelp\("([a-z][a-z0-9_]*)"', help_content))
        self.assertEqual(documented_names, public_names)
        for name in re.findall(r'"(\$[a-z]+)"', compiler):
            self.assertIn(name, help_content)
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        for name in ("set", "isdefined", "sequence", "while"):
            self.assertIn(name, editor)

    def test_new_builtins_require_help_and_example_synchronization(self) -> None:
        development = (ROOT / "docs" / "PLUGIN_DEVELOPMENT.md").read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "dsl-plugin-development" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("新增或修改 DSL 内建函数时，必须同步更新插件帮助", development)
        self.assertIn("还必须同步更新 `editor.py` 的 Agent 规则和 `docs/AGENT.md`", development)
        self.assertIn("Every new public built-in must be added", skill)
        self.assertIn("also update the Agent contract", skill)
        agent_documentation = (ROOT / "docs" / "AGENT.md").read_text(encoding="utf-8")
        for text in ("编辑", "解释", "set", "isdefined", "sequence", "while", "Agent texture slots"):
            self.assertIn(text, agent_documentation)
        help_content = (PACKAGE / "help_content.py").read_text(encoding="utf-8")
        for path in (ROOT / "examples").glob("*.dsl"):
            self.assertIn(f'"{path.stem}":', help_content)

    def test_editor_and_hover_help_support_chinese(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn('"symbols": "变量"', editor)
        self.assertIn('"close_title": "存在未编译的 DSL 修改"', editor)
        self.assertIn('"copy_graph_tip": "将最近成功的 Graph IR 复制为 JSON"', editor)
        self.assertIn("self._editor.set_language(self._language)", editor)
        self.assertIn("_BUILTIN_HELP_ZH", code_editor)
        self.assertIn("在当前 DSL 源码中声明", code_editor)

    def test_editor_localizes_compile_log_and_dsl9_diagnostics(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn('"compile_success": "编译成功，已生成 {nodes} 个 Designer 节点。"', editor)
        self.assertIn('"preview_success": "函数图预览：{nodes} 个 Designer 节点；输出 IR 节点为 {output}。未修改函数图。"', editor)
        self.assertIn("def _diagnostic_message", editor)
        self.assertIn('code == "DSL9010"', editor)
        self.assertIn("已插入 {count} 个显式整数到浮点转换节点", editor)
        for icon_name in (
            "symbols.svg", "find.svg", "log.svg", "results.svg", "help.svg",
            "examples.svg", "restore.svg", "language.svg", "dsl-icon.svg",
        ):
            icon = PACKAGE / "icons" / icon_name
            if icon_name == "dsl-icon.svg":
                icon = PACKAGE / icon_name
            self.assertTrue(icon.exists(), icon_name)
            self.assertIn("<svg", icon.read_text(encoding="utf-8"))

    def test_editor_exposes_navigation_and_bracket_editing(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("QInputDialog", editor)
        self.assertIn("_goto_line", editor)
        self.assertIn("_cursor_status", editor)
        self.assertIn("_indent_selection", code_editor)
        self.assertIn("self._BRACKETS.values()", code_editor)

    def test_editor_exposes_symbol_rename_and_occurrence_highlighting(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("_rename_symbol", editor)
        self.assertIn('QKeySequence("F2")', editor)
        self.assertIn("rename_identifier", code_editor)
        self.assertIn("_word_occurrence_selections", code_editor)

    def test_editor_exposes_diagnostic_navigation_shortcuts(self) -> None:
        editor = (PACKAGE / "editor.py").read_text(encoding="utf-8")
        self.assertIn('QKeySequence("F8")', editor)
        self.assertIn('QKeySequence("Shift+F8")', editor)
        self.assertIn("_jump_diagnostic", editor)

    def test_plugin_reuses_one_editor_per_graph(self) -> None:
        plugin = (PACKAGE / "plugin.py").read_text(encoding="utf-8")
        self.assertIn("self._editors", plugin)
        self.assertIn("editor.raise_()", plugin)
        self.assertIn("editor.activateWindow()", plugin)
        self.assertIn("graph_key", plugin)
        self.assertNotIn("_tab_keys_by_graph_view", plugin)
        self.assertNotIn("_observe_current_function_graph", plugin)
        self.assertNotIn("_graph_watch_timer", plugin)
        self.assertNotIn("self._editor_window.add_graph_tab", plugin)

    def test_code_editor_exposes_dsl_autocomplete(self) -> None:
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        self.assertIn("import re", code_editor)
        self.assertIn("native_completion_candidates", code_editor)
        self.assertIn("QCompleter", code_editor)
        self.assertIn("_show_completions", code_editor)
        self.assertIn("_insert_completion", code_editor)
        self.assertNotIn("DESIGNER_VARIABLES", code_editor)
        self.assertIn("_declared_identifiers", code_editor)
        self.assertIn("Key_Tab", code_editor)
        self.assertIn("_accept_current_completion", code_editor)
        self.assertIn("MatchStartsWith", code_editor)

    def test_code_editor_exposes_function_hover_help(self) -> None:
        code_editor = (PACKAGE / "code_editor.py").read_text(encoding="utf-8")
        help_content = (PACKAGE / "help_content.py").read_text(encoding="utf-8")
        self.assertIn("FUNCTION_HELP", code_editor)
        self.assertIn("EDITOR_FUNCTION_HELP", code_editor)
        self.assertIn("sample_color", help_content)
        for function_name in (
            "get_bool", "get_int", "get_int2", "get_int3", "get_int4",
            "get_float", "get_float2", "get_float3", "get_float4", "get_string",
            "sample_gray", "sample_color", "decode_snorm", "dot",
            "abs", "min", "max", "clamp", "saturate", "lerp", "pow",
            "sqrt", "rsqrt", "floor", "ceil", "frac",
            "sign", "step", "smoothstep", "length", "distance", "normalize",
            "cross", "reflect", "radians", "degrees", "rcp", "mad",
            "to_float", "to_float2", "to_float3", "to_float4",
        ):
            self.assertIn(function_name, help_content)
        for variable_name in (
            "$time", "$pos", "$sizelog2", "$size", "$physicalsize",
            "$normalformat", "$tiling", "$pixelratio", "$uvtile",
        ):
            self.assertIn(variable_name, help_content)
        self.assertIn("QToolTip.showText", code_editor)
        self.assertIn("event.pos()", code_editor)
        self.assertIn("event.globalPos()", code_editor)
        self.assertIn("_declared_identifier_types", code_editor)
        self.assertIn("Declared in this DSL source.", code_editor)

    def test_math_lowering_uses_compatible_designer_nodes(self) -> None:
        lowering = (PACKAGE / "lowering.py").read_text(encoding="utf-8")
        self.assertNotIn('self._new_node("lerp", node["id"])', lowering)
        self.assertNotIn('"clamp": "clamp"', lowering)
        self.assertNotIn('"rsqrt": "rsqrt"', lowering)
        self.assertIn("_FRAME_POSITION", lowering)

    def test_rust_extension_configuration_exists(self) -> None:
        cargo = (ROOT / "native" / "dsl_compiler" / "Cargo.toml").read_text(encoding="utf-8")
        self.assertIn('crate-type = ["cdylib"]', cargo)
        self.assertIn("pyo3", cargo)

    def test_rust_reports_explicit_numeric_conversion_nodes(self) -> None:
        compiler = (ROOT / "native" / "dsl_compiler" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn('"DSL9010"', compiler)
        self.assertIn("ConvertIntToFloat", compiler)

    def test_native_compiler_exposes_diagnostic_and_language_metadata_interfaces(self) -> None:
        compiler = (ROOT / "native" / "dsl_compiler" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("fn diagnose", compiler)
        self.assertIn("fn get_language_metadata", compiler)
        boundary = (PACKAGE / "compiler.py").read_text(encoding="utf-8")
        self.assertIn("def language_metadata", boundary)

    def test_rust_enforces_graph_ir_node_limit_before_designer_lowering(self) -> None:
        compiler = (ROOT / "native" / "dsl_compiler" / "src" / "lib.rs").read_text(encoding="utf-8")
        self.assertIn("const MAX_GRAPH_NODES: usize = 4096", compiler)
        self.assertIn('"DSL1501"', compiler)

    def test_native_build_and_packaging_include_integrity_audit(self) -> None:
        builder = (ROOT / "scripts" / "build-native.ps1").read_text(encoding="utf-8")
        packager = (ROOT / "scripts" / "package-plugin.ps1").read_text(encoding="utf-8")
        self.assertIn("native_manifest.json", builder)
        self.assertIn("python_version", builder)
        self.assertIn("native_manifest.json", packager)
        self.assertIn("Refusing to package internal or debug files", packager)
        self.assertIn('"SKILL.md"', packager)
        self.assertIn("strip = \"symbols\"", (ROOT / "native" / "Cargo.toml").read_text(encoding="utf-8"))
        self.assertIn("rustc_version", builder)
        self.assertIn("built_at_utc", builder)


if __name__ == "__main__":
    unittest.main()
