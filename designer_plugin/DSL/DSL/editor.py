"""Minimal PySide6 editor shell for the first plugin milestone."""

from __future__ import annotations

import difflib
import html
import json
import re
from uuid import uuid4
from typing import Any

from PySide6.QtCore import QEvent, QSettings, Qt, QThread, Signal, QTimer
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPalette, QShortcut, QTextCursor, QTextFormat
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFrame,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QInputDialog,
    QMenu,
    QPushButton,
    QTextBrowser,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QSizePolicy,
    QSplitter,
    QScrollArea,
    QTabBar,
    QVBoxLayout,
    QWidget,
)

from .agent_client import (
    AgentClient,
    AgentError,
    AgentSettings,
    extract_dsl_source,
    texture_slot_assumption_line,
    texture_sample_slots,
)
from .compiler import (
    _plugin_version,
    compile_source,
    language_metadata,
)
from .code_editor import DslCodeEditor
from .ui_theme import TranslatedLabel, code_font, editor_style, interface_font
from .formatter import format_source
from .mcp_service import COMPILER_LIMITS_RULE, graph_tab_code, source_revision
from .graph_parameters import graph_parameter_tools
from .source_guidance import sample_input_annotation_issues
from .help_content import (
    DESIGNER_VARIABLE_HELP,
    DSL_TYPES,
    EDITOR_FUNCTIONS,
    EXAMPLE_TITLES,
    load_examples,
)
from .designer_api import DesignerApi, InputProbeError, OutputTypeProbeError
from .lowering import DESIGNER_ERRORS


def mcp_connection_config(info: dict[str, str]) -> str:
    return json.dumps({
        "transport": "streamable-http",
        "url": info.get("public_url", ""),
        "headers": {"Authorization": "Bearer " + info.get("token", "")},
    }, indent=2)


def mcp_connection_prompt(info: dict[str, str]) -> str:
    return (
        "Connect to this MCP server using Streamable HTTP:\n"
        f"URL: {info.get('public_url', '')}\n"
        f"Authorization header: Bearer {info.get('token', '')}\n"
        "Initialize the MCP session and list its tools. "
        "Use the available MCP tools for my next request."
    )


DEFAULT_SOURCE = """// Agent texture slots: 0=base color
// Input 0: connect=color texture to process; purpose=sample_color supplies the source color; notes=UV comes from $pos and this connection is not verified.
// Parameter strength: scales the sampled color; recommended range 0.0-1.0.
float strength = 0.5;
float2 uv = get_float2(\"$pos\");
float4 color = sample_color(uv, 0, 0);
return color * strength;
"""

HELP_EXAMPLES = load_examples()

_SETTINGS_GROUP = "DslEditorWindow"
_GEOMETRY_KEY = "geometry"
_LANGUAGE_KEY = "language"
_AGENT_SPLITTER_KEY = "agent_splitter_state"
_SYMBOLS_SPLITTER_KEY = "symbols_splitter_state"
_AGENT_HISTORY_LIMIT = 6
_MAX_AGENT_HISTORY_CHARS = 12 * 1024
_MAX_AGENT_DIAGNOSTICS_CHARS = 6 * 1024
_AGENT_EVENT_LOG_LIMIT = 128
_AGENT_SESSION_LIMIT = 48
_MAX_AGENT_SESSION_CHARS = 64 * 1024

TRANSLATIONS = {
    "en": {
        "window_title": "DSL Function Graph Editor",
        "compile": "Compile",
        "save": "Save",
        "preview": "Preview",
        "more": "More",
        "mcp_configuration": "MCP configuration",
        "symbols": "Symbols",
        "find_replace": "Find / Replace",
        "log": "Log",
        "restore": "Restore successful",
        "help": "Help",
        "about": "About",
        "about_version": "Version",
        "about_compatibility": "Supported Designer version",
        "about_independent": "Independent plugin, not affiliated with Adobe.",
        "language": "中文",
        "find": "Find",
        "replace": "Replace",
        "next": "Next",
        "all": "All",
        "errors_only": "Errors only",
        "clear_log": "Clear log",
        "copy_diagnostics": "Copy diagnostics",
        "copy_graph_ir": "Copy Graph IR",
        "find_placeholder": "Find text",
        "replace_placeholder": "Replacement",
        "close_find": "Close find and replace",
        "show_variables": "Show declared variables",
        "show_log": "Show compilation log",
        "language_tip": "Switch interface language / 切换界面语言",
        "ready": "Ready. Press Ctrl+Enter or click Compile.",
        "help_title": "DSL Help",
        "load_example": "Load into editor",
        "saved": "Saved DSL source to this function graph.",
        "restored": "Restored DSL source from this function graph.",
        "no_diagnostics": "No diagnostics.",
        "find_empty": "Enter text to find.",
        "replace_empty": "Enter text to replace.",
        "compiling": "Compiling DSL source...",
        "already_compiling": "Compilation is already running.",
        "formatted": "Source formatted.",
        "already_formatted": "Source is already formatted.",
        "rename_cursor": "Place the cursor on a variable before renaming.",
        "rename_invalid": "Rename cancelled: invalid or unchanged name.",
        "save_tip": "Save DSL source into this function graph",
        "preview_tip": "Validate and preview the generated Designer node count",
        "restore_tip": "Replace the editor contents with the last successful source",
        "help_tip": "Open DSL language and editor help",
        "about_tip": "About DSL and legal information",
        "diagnostics_tip": "Show only errors in Diagnostics",
        "clear_log_tip": "Clear compilation log",
        "copy_diagnostics_tip": "Copy diagnostics and source locations to the clipboard",
        "copy_graph_tip": "Copy the last successful Graph IR as JSON",
        "close_compile": "Compilation cancellation requested. Close the editor after it finishes.",
        "close_title": "Uncompiled DSL changes",
        "close_message": "Save the current DSL source before closing? The graph will not be recompiled.",
        "go_to_line": "Go to line",
        "line": "Line:",
        "rename_title": "Rename symbol",
        "new_name": "New name:",
        "no_source": "No successful source is available yet.",
        "restore_title": "Restore successful source",
        "restore_message": "Replace the current editor contents with the last successful source?",
        "restore_done": "Restored the last successful DSL source. Compile to update the graph.",
        "cancelled": "Compilation cancelled. No graph changes made.",
        "cancel_requested": "Cancellation requested. The graph will remain unchanged.",
        "copied_diagnostics": "Diagnostics copied to clipboard.",
        "no_graph_ir": "No successful Graph IR is available yet.",
        "copied_graph_ir": "Last successful Graph IR copied to clipboard.",
        "line_column": "Ln {line}, Col {column}",
        "symbol_line": "Ln {line}",
        "diagnostics": "Diagnostics: {errors} error(s), {warnings} warning(s)",
        "diagnostics_empty": "Diagnostics: 0 error(s), 0 warning(s)",
        "compile_requested": "Compile requested.",
        "compile_cancelled_log": "Compilation cancelled before Designer graph lowering.",
        "compile_success": "Compilation succeeded. Generated {nodes} Designer nodes.",
        "compile_success_log": "Compilation succeeded; generated {nodes} Designer nodes.",
        "preview_requested": "Graph preview requested.",
        "preview_success": "Graph preview: {nodes} Designer nodes; output IR node {output}. No graph changes made.",
        "preview_log": "Preview: {nodes} nodes; output {output}.",
        "agent": "Agent",
        "agent_panel_tip": "Show or hide Agent panel",
        "agent_ready": "Ready",
        "agent_generating": "Generating...",
        "agent_updated": "Source updated. Not saved or compiled. Press Ctrl+Z to undo.",
        "agent_no_source": "The Agent response did not contain one complete DSL code block. Source unchanged.",
        "agent_candidate_invalid": "Agent candidate failed DSL validation. Source unchanged.",
        "agent_candidate_same": "Agent returned the current source. No change applied.",
        "agent_retrying": "Agent candidate failed DSL validation. Retrying with diagnostics (up to 3 repairs).",
        "agent_candidate_valid": "DSL validated. Designer compatibility will be checked on Compile.",
        "agent_input": "Describe the DSL change or ask about current diagnostics.",
        "agent_send": "Send",
        "agent_stop": "Stop",
        "agent_settings": "Agent settings",
        "agent_context": "Sends current DSL source and diagnostics.",
        "agent_new_chat": "New chat",
        "agent_history": "{count} messages",
        "agent_reasoning": "Thinking",
        "agent_reasoning_complete": "Thinking complete, {lines} lines",
        "agent_view_diff": "View diff",
        "agent_compile": "Compile",
        "agent_undo": "Undo",
        "agent_no_diff": "No Agent source change to compare.",
        "agent_diff_title": "Agent source diff",
        "agent_model_unconfigured": "Configure Agent",
        "agent_shortcut": "Ctrl+Shift+Enter to send",
        "agent_reasoning_effort": "Reasoning",
        "agent_mode_edit": "Edit",
        "agent_mode_explain": "Explain",
        "agent_copy_repair": "Copy repair prompt",
        "agent_repair_copied": "Repair prompt copied to clipboard.",
        "agent_auto_apply": "Auto apply validated DSL",
        "agent_assumptions_missing": "Agent candidate must document every sampled input's role, required image, purpose, and notes before the DSL code. Source unchanged.",
        "agent_candidate_held": "DSL validated. Auto apply is disabled; review the diff before applying manually.",
        "agent_apply": "Apply",
        "expected_output_types": "Expected output: {types}",
        "expected_output_types_unavailable": "Expected output: unavailable ({reason})",
        "pos_input_available": "$pos input: available",
        "pos_input_unavailable": "$pos input: unavailable",
        "sampling_available": "Sampling nodes: available",
        "sampling_unavailable": "Sampling nodes: unavailable",
        "expected_inputs": "Detected inputs:",
        "force_compile_requested": "Force compile requested.",
        "agent_configure": "Configure Agent",
        "agent_base_url": "Base URL",
        "agent_model": "Model",
        "agent_api_key": "API Key",
        "agent_key_saved": "API Key saved with Windows encryption.",
        "agent_key_missing": "No API Key saved.",
        "agent_test": "Test connection",
        "agent_get_models": "Get models",
        "agent_save": "Save",
        "agent_clear_key": "Clear API Key",
        "agent_connection_ok": "Connection succeeded.",
        "agent_cancelled": "Agent request stopped. Source unchanged.",
        "agent_tokens": "Current request: about {count} tokens",
        "agent_generating_card": "Analyzing the current DSL and diagnostics...",
        "agent_new_messages": "New messages below",
        "agent_result": "DSL result",
        "agent_result_valid": "Validated · based on current source · not applied",
        "agent_result_applied": "Applied · not compiled",
        "agent_result_compiled": "Compiled · generated {nodes} Designer nodes",
        "agent_result_stale": "Based on an earlier source version",
        "agent_result_stale_detail": "The editor changed after this result was created. Apply is disabled to avoid overwriting your work.",
        "agent_changes": "+{added} / -{removed} lines · Return: {return_type} · New texture slots: {slots}",
        "agent_new_chat_title": "Start a new Agent chat?",
        "agent_new_chat_message": "This clears the conversation and pending result. Your editor source and unsent draft stay unchanged.",
        "hide_panel": "Collapse panel",
        "source_title": "DSL source",
        "source_modified": "Unsaved",
        "source_saved": "Saved",
        "symbol_name": "Name",
        "symbol_type": "Type",
        "symbol_location": "Line",
        "graph_context": "Graph inputs / output",
        "reasoning_none": "None",
        "reasoning_low": "Low",
        "reasoning_medium": "Medium",
        "reasoning_high": "High",
        "role_you": "You",
        "role_validation": "Validation",
        "role_error": "Agent error",
        "role_source": "Source",
        "missing_slots": "Missing slots: {slots}",
        "output_probing": "Expected output: probing...",
        "output_testing": "Expected output: testing {type_name}...",
        "none": "none",
        "selected_node": "Selected DSL node: line {line}, column {column}.",
        "renamed": "Renamed {count} occurrence(s) of '{name}'.",
        "find_missing": "No matches for '{query}'.",
        "find_found": "Found '{query}'.",
        "replaced": "Replaced {count} occurrence(s).",
        "source_restore_failed": "DSL3002: Unable to restore DSL source: {error}",
        "source_save_failed": "DSL3002: Unable to save DSL source: {error}",
        "diagnostics_prepare_failed": "DSL3001: Unable to prepare diagnostics: {error}",
    },
    "zh": {
        "window_title": "DSL 函数图编辑器",
        "compile": "编译",
        "save": "保存",
        "preview": "预览",
        "more": "更多",
        "mcp_configuration": "MCP 配置",
        "symbols": "变量",
        "find_replace": "查找 / 替换",
        "log": "日志",
        "restore": "恢复成功版本",
        "help": "帮助",
        "about": "关于",
        "about_version": "版本",
        "about_compatibility": "支持的 Designer 版本",
        "about_independent": "独立开发的插件，与 Adobe 无隶属关系。",
        "language": "English",
        "find": "查找",
        "replace": "替换",
        "next": "下一个",
        "all": "全部",
        "errors_only": "仅错误",
        "clear_log": "清除日志",
        "copy_diagnostics": "复制诊断",
        "copy_graph_ir": "复制 Graph IR",
        "find_placeholder": "输入查找内容",
        "replace_placeholder": "输入替换内容",
        "close_find": "关闭查找和替换",
        "show_variables": "显示已声明变量",
        "show_log": "显示编译日志",
        "language_tip": "切换界面语言 / Switch interface language",
        "ready": "就绪。按 Ctrl+Enter 或点击“编译”。",
        "help_title": "DSL 帮助",
        "load_example": "加载到编辑器",
        "saved": "已将 DSL 源码保存到当前函数图。",
        "restored": "已从当前函数图恢复 DSL 源码。",
        "no_diagnostics": "没有诊断信息。",
        "find_empty": "请输入要查找的内容。",
        "replace_empty": "请输入要替换的内容。",
        "compiling": "正在编译 DSL 源码……",
        "already_compiling": "编译正在进行中。",
        "formatted": "源码格式化完成。",
        "already_formatted": "源码已经是格式化状态。",
        "rename_cursor": "请将光标放在变量上再重命名。",
        "rename_invalid": "重命名已取消：名称无效或没有变化。",
        "save_tip": "将 DSL 源码保存到当前函数图",
        "preview_tip": "验证并预览生成的 Designer 节点数量",
        "restore_tip": "将编辑器内容替换为最近一次成功的源码",
        "help_tip": "打开 DSL 语言和编辑器帮助",
        "about_tip": "查看 DSL 信息及法律页面",
        "diagnostics_tip": "仅显示诊断中的错误",
        "clear_log_tip": "清除编译日志",
        "copy_diagnostics_tip": "复制诊断信息和源码位置",
        "copy_graph_tip": "将最近成功的 Graph IR 复制为 JSON",
        "close_compile": "已请求取消编译。编译完成后才能关闭编辑器。",
        "close_title": "存在未编译的 DSL 修改",
        "close_message": "关闭前保存当前 DSL 源码吗？函数图不会重新编译。",
        "go_to_line": "跳转到行",
        "line": "行号：",
        "rename_title": "重命名变量",
        "new_name": "新名称：",
        "no_source": "还没有成功的源码版本。",
        "restore_title": "恢复成功版本",
        "restore_message": "将当前编辑器内容替换为最近一次成功的源码吗？",
        "restore_done": "已恢复最近一次成功的 DSL 源码。请重新编译以更新函数图。",
        "cancelled": "编译已取消，函数图没有变化。",
        "cancel_requested": "已请求取消，函数图将保持不变。",
        "copied_diagnostics": "诊断信息已复制到剪贴板。",
        "no_graph_ir": "还没有成功的 Graph IR。",
        "copied_graph_ir": "最近一次成功的 Graph IR 已复制到剪贴板。",
        "line_column": "第 {line} 行，第 {column} 列",
        "symbol_line": "第 {line} 行",
        "diagnostics": "诊断：{errors} 个错误，{warnings} 个警告",
        "diagnostics_empty": "诊断：0 个错误，0 个警告",
        "compile_requested": "已请求编译。",
        "compile_cancelled_log": "已在写入 Designer 函数图前取消编译。",
        "compile_success": "编译成功，已生成 {nodes} 个 Designer 节点。",
        "compile_success_log": "编译成功；已生成 {nodes} 个 Designer 节点。",
        "preview_requested": "已请求函数图预览。",
        "preview_success": "函数图预览：{nodes} 个 Designer 节点；输出 IR 节点为 {output}。未修改函数图。",
        "preview_log": "预览：{nodes} 个节点；输出为 {output}。",
        "agent": "Agent",
        "agent_panel_tip": "显示或隐藏 Agent 面板",
        "agent_ready": "就绪",
        "agent_generating": "正在生成...",
        "agent_updated": "源码已更新，未保存、未编译。按 Ctrl+Z 撤回。",
        "agent_no_source": "Agent 回复未包含唯一完整 DSL 代码块，源码未修改。",
        "agent_candidate_invalid": "Agent 候选代码未通过 DSL 校验，源码未修改。",
        "agent_candidate_same": "Agent 返回了当前源码，未应用修改。",
        "agent_retrying": "Agent 候选代码未通过 DSL 校验，正携带诊断自动修复（最多 3 次）。",
        "agent_candidate_valid": "DSL 校验通过。Designer 兼容性将在编译时检查。",
        "agent_input": "描述要修改的 DSL，或询问当前诊断。",
        "agent_send": "发送",
        "agent_stop": "停止",
        "agent_settings": "Agent 设置",
        "agent_context": "将发送当前 DSL 源码和诊断。",
        "agent_new_chat": "新建会话",
        "agent_history": "{count} 条消息",
        "agent_reasoning": "推理过程",
        "agent_reasoning_complete": "推理完成，共 {lines} 行",
        "agent_view_diff": "查看差异",
        "agent_compile": "编译",
        "agent_undo": "撤销",
        "agent_no_diff": "没有可比较的 Agent 源码变更。",
        "agent_diff_title": "Agent 源码差异",
        "agent_model_unconfigured": "配置 Agent",
        "agent_shortcut": "Ctrl+Shift+Enter 发送",
        "agent_reasoning_effort": "推理强度",
        "agent_mode_edit": "编辑",
        "agent_mode_explain": "解释",
        "agent_copy_repair": "复制修复请求",
        "agent_repair_copied": "修复请求已复制到剪贴板。",
        "agent_auto_apply": "自动应用已验证 DSL",
        "agent_assumptions_missing": "Agent 候选代码必须在源码开头说明每个采样端口的角色、所需图像、用途与必要备注；源码未修改。",
        "agent_candidate_held": "DSL 校验通过。自动应用已关闭，请先查看差异后手动应用。",
        "agent_apply": "应用",
        "expected_output_types": "预期输出：{types}",
        "expected_output_types_unavailable": "预期输出：不可用（{reason}）",
        "pos_input_available": "$pos 输入：可用",
        "pos_input_unavailable": "$pos 输入：不可用",
        "sampling_available": "采样节点：可用",
        "sampling_unavailable": "采样节点：不可用",
        "expected_inputs": "读取到的输入：",
        "force_compile_requested": "已请求强制编译。",
        "agent_configure": "配置 Agent",
        "agent_base_url": "Base URL",
        "agent_model": "模型",
        "agent_api_key": "API Key",
        "agent_key_saved": "API Key 已使用 Windows 加密存储。",
        "agent_key_missing": "未保存 API Key。",
        "agent_test": "测试连接",
        "agent_get_models": "获取模型",
        "agent_save": "保存",
        "agent_clear_key": "清除 API Key",
        "agent_connection_ok": "连接成功。",
        "agent_cancelled": "Agent 请求已停止，源码未修改。",
        "agent_tokens": "当前请求约 {count} tokens",
        "agent_generating_card": "正在分析当前 DSL 与诊断。",
        "agent_new_messages": "下方有新消息",
        "agent_result": "DSL 结果",
        "agent_result_valid": "已验证 · 基于当前源码 · 未应用",
        "agent_result_applied": "已应用 · 未编译",
        "agent_result_compiled": "已编译 · 已生成 {nodes} 个 Designer 节点",
        "agent_result_stale": "基于较早版本",
        "agent_result_stale_detail": "此结果返回后编辑器源码已变更。为避免覆盖你的修改，已禁用应用操作。",
        "agent_changes": "+{added} / -{removed} 行 · 返回：{return_type} · 新增纹理槽位：{slots}",
        "agent_new_chat_title": "新建 Agent 会话？",
        "agent_new_chat_message": "将清除会话和待处理结果。编辑器源码与未发送草稿不会改变。",
        "hide_panel": "收起面板",
        "source_title": "DSL 源码",
        "source_modified": "未保存",
        "source_saved": "已保存",
        "symbol_name": "名称",
        "symbol_type": "类型",
        "symbol_location": "行号",
        "graph_context": "图输入／输出",
        "reasoning_none": "无",
        "reasoning_low": "低",
        "reasoning_medium": "中",
        "reasoning_high": "高",
        "role_you": "你",
        "role_validation": "校验",
        "role_error": "Agent 错误",
        "role_source": "源码",
        "missing_slots": "缺少纹理槽：{slots}",
        "output_probing": "预期输出：检测中…",
        "output_testing": "预期输出：正在检测 {type_name}…",
        "none": "无",
        "selected_node": "已选中 DSL 节点：第 {line} 行，第 {column} 列。",
        "renamed": "已重命名“{name}”的 {count} 处引用。",
        "find_missing": "未找到“{query}”。",
        "find_found": "已找到“{query}”。",
        "replaced": "已替换 {count} 处。",
        "source_restore_failed": "DSL3002：无法恢复 DSL 源码：{error}",
        "source_save_failed": "DSL3002：无法保存 DSL 源码：{error}",
        "diagnostics_prepare_failed": "DSL3001：无法准备诊断信息：{error}",
    },
}

_DIAGNOSTIC_MESSAGES_ZH = {
    "DSL1001": "源码不能为空。",
    "DSL1101": "包含无法识别的字符。",
    "DSL1102": "字符串字面量未结束。",
    "DSL1103": "逻辑表达式必须使用 && 或 ||。",
    "DSL1104": "科学计数法的指数部分至少需要一位数字。",
    "DSL1105": "块注释未结束。",
    "DSL1201": "应为带类型的变量声明或 return 语句。",
    "DSL1202": "return 表达式后缺少分号 `;`。",
    "DSL1203": "类型之后缺少变量名。",
    "DSL1204": "变量名之后缺少赋值符号 `=`。",
    "DSL1205": "变量声明后缺少分号 `;`。",
    "DSL1206": "条件表达式中缺少 `:`。",
    "DSL1207": "`.` 之后缺少向量分量名称。",
    "DSL1208": "表达式后缺少右括号 `)`。",
    "DSL1209": "此处需要一个表达式。",
    "DSL1210": "函数参数后缺少右括号 `)`。",
    "DSL1214": "暂不支持语句级 if 块；请使用条件表达式。",
    "DSL1302": "使用了未声明的变量。",
    "DSL1303": "调用了不受支持的函数。",
    "DSL1304": "函数或构造器的参数类型、数量不符合要求。",
    "DSL1305": "变量初始值与声明类型不兼容。",
    "DSL1306": "一元运算符不能应用于当前类型。",
    "DSL1307": "二元运算符两侧的类型无法组合。",
    "DSL1308": "条件表达式的条件或两个分支类型不兼容。",
    "DSL1309": "向量分量选择（swizzle）无效。",
    "DSL1310": "变量重复声明。",
    "DSL1311": "程序必须包含一个 return 语句。",
    "DSL1312": "声明的类型不受 DSL 支持。",
    "DSL1313": "程序只支持一个 return 语句。",
    "DSL1314": "矩阵构造器需要正确数量的 float 标量参数。",
    "DSL1315": "采样函数的 input_index 与 filtering 必须是编译期整数常量。",
    "DSL1401": "无法为没有输出的程序生成函数图。",
    "DSL1402": "变量没有可用的函数图中间值。",
    "DSL1404": "无法将当前类型转换为目标类型。",
    "DSL1405": "表达式缺少语义类型信息。",
    "DSL1406": "声明的类型未知。",
    "DSL1407": "矩阵列数与向量维度不匹配。",
    "DSL1501": "生成的函数图节点数超过允许的最大值。",
    "DSL1502": "生成的函数图深度超过允许的最大值。",
    "DSL1503": "矩阵宏数量超过允许的最大值。",
    "DSL2001": "变量已声明但从未使用。",
    "DSL3001": "编译器执行失败。",
    "DSL3002": "无法完成与 Designer 函数图的数据操作。",
    "DSL9001": "未安装原生编译器模块。",
    "DSL9002": "DSL 编译完成。",
    "DSL9003": "原生编译器完整性清单无效或缺失。",
    "DSL9004": "原生编译器文件完整性校验失败。",
    "DSL9005": "原生编译器与插件版本不匹配。",
    "DSL9010": "已插入显式的整数到浮点转换节点。",
    "DSL9011": "函数图规模较大，将使用受限的稳定网格布局。",
    "DSL9020": "函数图已生成，可在 Designer 中查看节点布局。",
}


class _CompileWorker(QThread):
    """Runs compiler-only work away from Designer's UI and graph API thread."""

    completed = Signal(int, object)

    def __init__(self, request_id: int, source: str, context: dict[str, Any] | None = None) -> None:
        super().__init__()
        self._request_id = request_id
        self._source = source
        self._context = context or {}

    def run(self) -> None:
        try:
            response = compile_source(self._source, context=self._context)
        except DESIGNER_ERRORS as error:
            response = error
        except BaseException as error:
            # Always notify the UI thread. An unexpected lowering/compiler
            # exception must become a diagnostic instead of a stuck worker.
            response = error
        self.completed.emit(self._request_id, response)


class _AboutDialog(QDialog):
    """Show the installed plugin version and Designer compatibility."""

    def __init__(self, parent: QWidget, language: str) -> None:
        super().__init__(parent)
        text = TRANSLATIONS[language]
        self.setWindowTitle(text["about"])
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        name = QLabel("DSL Function Graph Editor")
        name.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(name)
        details = QGridLayout()
        details.addWidget(QLabel(text["about_version"]), 0, 0)
        self._version = QLabel(_plugin_version())
        details.addWidget(self._version, 0, 1)
        details.addWidget(QLabel(text["about_compatibility"]), 1, 0)
        details.addWidget(QLabel("Substance 3D Designer 16.0.3"), 1, 1)
        layout.addLayout(details)
        layout.addWidget(QLabel(text["about_independent"]))
        close_buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close_buttons.rejected.connect(self.reject)
        layout.addWidget(close_buttons)
        close = close_buttons.button(QDialogButtonBox.StandardButton.Close)
        if close is not None:
            close.setText("关闭" if language == "zh" else "Close")


class _AgentWorker(QThread):
    """Streams Agent text without accessing Designer or Qt widgets."""

    chunk = Signal(int, str, str)
    completed = Signal(int, object)

    def __init__(
        self,
        request_id: int,
        client: AgentClient,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__()
        self._request_id = request_id
        self._client = client
        self._messages = messages
        self._tools = tools
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True
        self._client.cancel()

    def run(self) -> None:
        try:
            response = ""
            tool_calls: list[dict[str, Any]] = []
            for kind, chunk in self._client.stream(self._messages, self._tools):
                if self._cancelled:
                    self.completed.emit(self._request_id, None)
                    return
                if kind == "content":
                    response += chunk
                elif kind == "tool_calls":
                    try:
                        value = json.loads(chunk)
                    except json.JSONDecodeError:
                        value = []
                    tool_calls = value if isinstance(value, list) else []
                self.chunk.emit(self._request_id, kind, chunk)
            if not self._cancelled:
                self.completed.emit(
                    self._request_id,
                    {"content": response, "tool_calls": tool_calls} if self._tools else response,
                )
            else:
                self.completed.emit(self._request_id, None)
        except BaseException as error:
            if not self._cancelled:
                self.completed.emit(self._request_id, error)
            else:
                self.completed.emit(self._request_id, None)


class _ModelListWorker(QThread):
    """Loads public model identifiers without accessing Qt widgets."""

    completed = Signal(object)

    def __init__(self, client: AgentClient) -> None:
        super().__init__()
        self._client = client

    def cancel(self) -> None:
        self._client.cancel()

    def run(self) -> None:
        try:
            self.completed.emit(self._client.list_models())
        except BaseException as error:
            self.completed.emit(error)


class _AgentSettingsDialog(QDialog):
    """Small user-local configuration dialog; the key is never displayed again."""

    def __init__(self, parent: QWidget, language: str) -> None:
        super().__init__(parent)
        self._language = language
        self._saved_api_key = ""
        self._reasoning_effort = "medium"
        self._test_worker: _AgentWorker | None = None
        self._model_list_worker: _ModelListWorker | None = None
        text = TRANSLATIONS[language]
        self.setWindowTitle(text["agent_settings"])
        self.setMinimumWidth(420)
        layout = QVBoxLayout(self)
        self._base_url = QLineEdit()
        self._model = QComboBox()
        self._model.setEditable(True)
        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.EchoMode.Password)
        for label, field in ((text["agent_base_url"], self._base_url), (text["agent_model"], self._model), (text["agent_api_key"], self._api_key)):
            layout.addWidget(QLabel(label))
            layout.addWidget(field)
        self._status = QLabel()
        layout.addWidget(self._status)
        actions = QHBoxLayout()
        self._clear_key = QPushButton(text["agent_clear_key"])
        self._clear_key.clicked.connect(self._clear_api_key)
        actions.addWidget(self._clear_key)
        self._get_models = QPushButton(text["agent_get_models"])
        self._get_models.clicked.connect(self._get_models_list)
        actions.addWidget(self._get_models)
        actions.addStretch()
        self._test = QPushButton(text["agent_test"])
        self._test.clicked.connect(self._test_connection)
        actions.addWidget(self._test)
        self._save = QPushButton(text["agent_save"])
        self._save.clicked.connect(self._save_settings)
        actions.addWidget(self._save)
        close_button = QPushButton("Close")
        close_button.clicked.connect(self.reject)
        actions.addWidget(close_button)
        layout.addLayout(actions)
        self._load_settings()

    def _load_settings(self) -> None:
        try:
            base_url, model, api_key, self._reasoning_effort = AgentSettings.load()
        except AgentError as error:
            self._status.setText(str(error))
            return
        self._base_url.setText(base_url)
        self._model.setCurrentText(model)
        self._saved_api_key = api_key
        self._status.setText(
            TRANSLATIONS[self._language]["agent_key_saved"] if api_key else TRANSLATIONS[self._language]["agent_key_missing"]
        )

    def closeEvent(self, event) -> None:
        if self._test_worker is not None:
            self._test_worker.cancel()
            self._test_worker.wait()
            self._test_worker = None
        if self._model_list_worker is not None:
            self._model_list_worker.cancel()
            self._model_list_worker.wait()
            self._model_list_worker = None
        super().closeEvent(event)

    def _save_settings(self) -> None:
        api_key = self._api_key.text() or self._saved_api_key
        try:
            AgentSettings.save(self._base_url.text(), self._model.currentText(), api_key, self._reasoning_effort)
        except AgentError as error:
            self._status.setText(str(error))
            return
        self._status.setText(
            TRANSLATIONS[self._language]["agent_key_saved"]
            if api_key
            else TRANSLATIONS[self._language]["agent_key_missing"]
        )
        self._saved_api_key = api_key
        self._api_key.clear()
        self.accept()

    def _clear_api_key(self) -> None:
        AgentSettings.clear_api_key()
        self._saved_api_key = ""
        self._api_key.clear()
        self._status.setText(TRANSLATIONS[self._language]["agent_key_missing"])

    def _test_connection(self) -> None:
        if self._test_worker is not None:
            return
        try:
            client = AgentClient(
                self._base_url.text(),
                self._model.currentText(),
                self._api_key.text() or self._saved_api_key,
                self._reasoning_effort,
            )
        except AgentError as error:
            self._status.setText(str(error))
            return
        self._test_worker = _AgentWorker(
            0,
            client,
            [
                {"role": "system", "content": "Reply with OK."},
                {"role": "user", "content": "Test connection."},
            ],
        )
        self._test_worker.completed.connect(self._finish_connection_test)
        self._test_worker.finished.connect(self._test_worker.deleteLater)
        self._test.setEnabled(False)
        self._status.setText(TRANSLATIONS[self._language]["agent_generating"])
        self._test_worker.start()

    def _finish_connection_test(self, _request_id: int, response: object) -> None:
        worker = self._test_worker
        self._test_worker = None
        self._test.setEnabled(True)
        if worker is not None and worker.isRunning():
            worker.wait()
        self._status.setText(
            TRANSLATIONS[self._language]["agent_connection_ok"]
            if isinstance(response, str)
            else str(response)
        )

    def _get_models_list(self) -> None:
        if self._model_list_worker is not None:
            return
        try:
            client = AgentClient(
                self._base_url.text(), "model-list", self._api_key.text() or self._saved_api_key
            )
        except AgentError as error:
            self._status.setText(str(error))
            return
        self._model_list_worker = _ModelListWorker(client)
        self._model_list_worker.completed.connect(self._finish_model_list)
        self._model_list_worker.finished.connect(self._model_list_worker.deleteLater)
        self._get_models.setEnabled(False)
        self._status.setText(TRANSLATIONS[self._language]["agent_generating"])
        self._model_list_worker.start()

    def _finish_model_list(self, response: object) -> None:
        worker = self._model_list_worker
        self._model_list_worker = None
        self._get_models.setEnabled(True)
        if worker is not None and worker.isRunning():
            worker.wait()
        if isinstance(response, BaseException):
            self._status.setText(str(response))
            return
        if not isinstance(response, list) or not all(isinstance(model, str) for model in response):
            self._status.setText("The Agent service returned an invalid model list.")
            return
        selected = self._model.currentText()
        self._model.clear()
        self._model.addItems(response)
        self._model.setCurrentText(selected)
        self._status.setText(
            f"Loaded {len(response)} model(s)." if self._language == "en" else f"已获取 {len(response)} 个模型。"
        )


class _DiffCodeEditor(DslCodeEditor):
    """Read-only DSL diff with source-line markers and non-destructive tinting."""

    def __init__(self, parent: QWidget | None = None) -> None:
        self._diff_selections: list[QTextEdit.ExtraSelection] = []
        super().__init__(parent)

    def set_diff(self, before: str, after: str) -> None:
        before_lines = before.splitlines()
        after_lines = after.splitlines()
        matcher = difflib.SequenceMatcher(a=before_lines, b=after_lines)
        rows: list[str] = []
        selections = []
        for tag, before_start, before_end, after_start, after_end in matcher.get_opcodes():
            if tag in ("equal", "delete", "replace"):
                for index, line in enumerate(before_lines[before_start:before_end], start=before_start + 1):
                    rows.append(f"- {index:>4}  {line}" if tag != "equal" else f"  {index:>4}  {line}")
                    if tag != "equal":
                        selections.append((len(rows) - 1, QColor("#4a2929")))
            if tag in ("insert", "replace"):
                for index, line in enumerate(after_lines[after_start:after_end], start=after_start + 1):
                    rows.append(f"+ {index:>4}  {line}")
                    selections.append((len(rows) - 1, QColor("#253d2b")))
        self.setPlainText("\n".join(rows) or "No changes.")
        self._diff_selections = []
        for line, color in selections:
            selection = QTextEdit.ExtraSelection()
            cursor = self.textCursor()
            cursor.movePosition(QTextCursor.MoveOperation.Start)
            cursor.movePosition(QTextCursor.MoveOperation.Down, QTextCursor.MoveMode.MoveAnchor, line)
            cursor.select(QTextCursor.SelectionType.LineUnderCursor)
            selection.cursor = cursor
            selection.format.setBackground(color)
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            self._diff_selections.append(selection)
        self._update_extra_selections()

    def _update_extra_selections(self) -> None:
        super()._update_extra_selections()
        editor_selections = self.extraSelections()
        self.setExtraSelections([*self._diff_selections, *editor_selections])


class _AgentDiffDialog(QDialog):
    """Read-only line diff for the latest Agent source replacement."""

    def __init__(self, parent: QWidget, language: str, before: str, after: str, metadata: str = "") -> None:
        super().__init__(parent)
        self.setWindowTitle(TRANSLATIONS[language]["agent_diff_title"])
        self.resize(820, 600)
        layout = QVBoxLayout(self)
        if metadata:
            layout.addWidget(QLabel(metadata))
        viewer = _DiffCodeEditor()
        viewer.setReadOnly(True)
        viewer.set_diff(before, after)
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        viewer.setFont(font)
        layout.addWidget(viewer)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class DslEditorWindow(QMainWindow):
    """Editor window that compiles DSL source into the active function graph."""

    closed = Signal()
    graph_tab_closed = Signal(str)

    def __init__(
        self,
        parent: QWidget,
        graph: Any,
        api: DesignerApi,
        mcp_controller: Any | None = None,
        mcp_connection_info: dict[str, str] | None = None,
        tab_key: str | None = None,
    ) -> None:
        super().__init__(parent)
        self._graph = graph
        self._api = api
        self._mcp_controller = mcp_controller
        self._mcp_connection_info = dict(mcp_connection_info or {})
        self._active_graph_key = tab_key or self._graph_key_for(graph)
        self._tab_graphs: dict[str, Any] = {self._active_graph_key: graph}
        self._graph_runtime: dict[str, dict[str, Any]] = {}
        self._switching_graph = False
        self._source_dirty = False
        self._diagnostics = ()
        self._diagnostic_index = -1
        self._last_successful_source: str | None = None
        self._last_graph_ir: dict[str, Any] | None = None
        self._last_compile_node_count: int | None = None
        self._compile_worker: _CompileWorker | None = None
        self._compile_request_id = 0
        self._compile_target_graph: Any | None = None
        self._compile_target_key = self._active_graph_key
        self._compile_source_snapshot = ""
        self._compile_cancelled = False
        self._compile_forced = False
        self._manual_job_id: str | None = None
        self._graph_health: dict[str, dict[str, Any]] = {}
        self._compile_click_timer = QTimer(self)
        self._compile_click_timer.setSingleShot(True)
        self._compile_click_timer.setInterval(220)
        self._compile_click_timer.timeout.connect(self._compile)
        self._output_probe_original: Any = None
        self._output_probe_candidate: Any = None
        self._output_probe_index = 0
        self._output_probe_allowed: list[str] = []
        self._output_probe_active = False
        self._pos_probe_available = False
        self._sampling_available = False
        self._pos_probe_attempts = 0
        self._pos_probe_timer = QTimer(self)
        self._pos_probe_timer.setSingleShot(True)
        self._pos_probe_timer.setInterval(250)
        self._pos_probe_timer.timeout.connect(self._start_pos_input_probe)
        self._live_diagnostic_worker: _CompileWorker | None = None
        self._live_diagnostic_request_id = 0
        self._live_diagnostic_source = ""
        self._agent_worker: _AgentWorker | None = None
        self._agent_request_id = 0
        self._agent_target_key: str | None = None
        self._agent_target_graph_id: str | None = None
        self._agent_source_snapshot: str | None = None
        self._agent_cancelled = False
        self._agent_final_started = False
        self._agent_prompt = ""
        self._agent_original_prompt = ""
        self._agent_retry_count = 0
        self._agent_tool_messages: list[dict[str, Any]] = []
        self._agent_tool_submit_count = 0
        self._agent_tool_pending: list[tuple[dict[str, Any], dict[str, Any]]] = []
        self._agent_tool_job_succeeded = False
        self._agent_repair_prompt = ""
        self._agent_events: list[str] = []
        self._agent_candidate_source: str | None = None
        self._agent_candidate_base_source: str | None = None
        self._agent_applied_source: str | None = None
        self._agent_pending_card: QWidget | None = None
        self._agent_last_response_card: QWidget | None = None
        self._agent_reasoning_card: QWidget | None = None
        self._agent_reasoning_card_view: QLabel | None = None
        self._agent_follow_latest = True
        self._agent_programmatic_scroll = False
        self._agent_stream_content = ""
        self._agent_result_state = ""
        self._agent_history: list[dict[str, str]] = []
        self._agent_session_cards: list[dict[str, str]] = []
        self._agent_reasoning = ""
        self._agent_reasoning_render_timer = QTimer(self)
        self._agent_reasoning_render_timer.setSingleShot(True)
        # Reflowing a growing wrapped label is expensive; batch streamed reasoning updates.
        self._agent_reasoning_render_timer.setInterval(500)
        self._agent_reasoning_render_timer.timeout.connect(self._flush_agent_reasoning)
        self._agent_diff: tuple[str, str] | None = None
        self._agent_stop_delay = QTimer(self)
        self._agent_stop_delay.setSingleShot(True)
        self._agent_stop_delay.setInterval(500)
        self._agent_stop_delay.timeout.connect(lambda: self._agent_stop_button.setEnabled(True))
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        self._language = str(settings.value(_LANGUAGE_KEY, "en"))
        settings.endGroup()
        if self._language not in TRANSLATIONS:
            self._language = "en"
        self._language_button: QToolButton | None = None
        self._agent_toolbar_button: QToolButton | None = None
        self.setWindowTitle(TRANSLATIONS[self._language]["window_title"])
        self.resize(960, 680)
        self._build_ui()
        self._restore_geometry()
        self._restore_source()
        self._set_source_dirty(False)
        self._graph_tabs.blockSignals(True)
        self._graph_tabs.addTab(self._graph_label(graph, tab_key=self._active_graph_key))
        self._graph_tabs.setTabData(0, self._active_graph_key)
        self._set_graph_tab_tooltip(0, self._active_graph_key)
        self._graph_tabs.blockSignals(False)
        self._refresh_target_label()
        self._capture_graph_runtime()
        self._selected_node_location: tuple[int, int] | None = None
        self._node_map: dict[str, dict[str, Any]] = {}
        self._selection_timer = QTimer(self)
        self._selection_timer.setInterval(250)
        self._selection_timer.timeout.connect(self._sync_selected_node_source)
        self._selection_timer.start()
        self._target_health_timer = QTimer(self)
        self._target_health_timer.setInterval(3000)
        self._target_health_timer.timeout.connect(self._check_target_health)
        self._target_health_timer.start()
        self._start_output_type_probe()
        # The host graph links are not always populated until the window enters the event loop.
        self._pos_probe_timer.start(0)

    def _start_output_type_probe(self) -> None:
        """Probe each temporary output node sequentially without delaying the editor."""
        try:
            self._output_probe_original = self._api.begin_output_type_probe(self._graph)
        except OutputTypeProbeError as error:
            self._expected_output_types.set_message('expected_output_types_unavailable', reason=str(error))
            return
        self._output_probe_active = True
        self._expected_output_types.set_message("output_probing")
        while self._output_probe_active:
            self._run_output_type_probe_step()

    def _run_output_type_probe_step(self) -> None:
        if not self._output_probe_active:
            return
        if self._output_probe_candidate is not None:
            try:
                self._api.remove_output_type_probe_node(self._graph, self._output_probe_candidate)
            except BaseException:
                pass
            self._output_probe_candidate = None
        definitions = self._api.output_type_definitions()
        if self._output_probe_index >= len(definitions):
            try:
                self._api.restore_output_type_probe(self._graph, self._output_probe_original)
            except BaseException:
                pass
            self._output_probe_active = False
            self._expected_output_types.set_message('expected_output_types', types=", ".join(self._output_probe_allowed) or TRANSLATIONS[self._language]["none"])
            return
        type_name, definition = definitions[self._output_probe_index]
        self._output_probe_index += 1
        self._expected_output_types.set_message("output_testing", type_name=type_name)
        try:
            self._output_probe_candidate = self._api.create_output_type_probe_node(self._graph, definition)
            self._api.set_output_type_probe_node(self._graph, self._output_probe_candidate)
            if self._api.output_type_probe_succeeded(self._graph, self._output_probe_candidate):
                self._output_probe_allowed.append(type_name)
        except BaseException:
            pass

    def _stop_output_type_probe(self) -> None:
        if not self._output_probe_active:
            return
        if self._output_probe_candidate is not None:
            try:
                self._api.remove_output_type_probe_node(self._graph, self._output_probe_candidate)
            except BaseException:
                pass
        try:
            self._api.restore_output_type_probe(self._graph, self._output_probe_original)
        except BaseException:
            pass
        self._output_probe_candidate = None
        self._output_probe_original = None
        self._output_probe_active = False

    def _start_pos_input_probe(self) -> None:
        self._pos_probe_attempts += 1
        try:
            self._pos_probe_available, self._sampling_available = self._api.function_input_capabilities(
                self._graph
            )
        except InputProbeError:
            self._pos_probe_available = False
            self._sampling_available = False
        # Designer can publish owner links after the view opens. Keep reading
        # briefly when neither capability is present; this never edits a graph.
        if self._pos_probe_attempts < 12 and not (
            self._pos_probe_available or self._sampling_available
        ):
            self._pos_probe_timer.start()
        else:
            self._pos_probe_timer.stop()
        self._refresh_function_capability_status()

    def _refresh_function_capability_status(self) -> None:
        text = TRANSLATIONS[self._language]
        self._pos_input_status.setText(
            text["pos_input_available"] if self._pos_probe_available else text["pos_input_unavailable"]
        )
        self._sampling_input_status.setText(
            text["sampling_available"] if self._sampling_available else text["sampling_unavailable"]
        )

    def closeEvent(self, event) -> None:
        if self._manual_job_id is not None and self._mcp_controller is not None:
            self._mcp_controller.cancel_job(self._manual_job_id)
            self._manual_job_id = None
        if self._agent_tool_pending:
            self._cancel_agent_request()
        self._pos_probe_timer.stop()
        if self._output_probe_active:
            if self._output_probe_candidate is not None:
                try:
                    self._api.remove_output_type_probe_node(self._graph, self._output_probe_candidate)
                except BaseException:
                    pass
            try:
                self._api.restore_output_type_probe(self._graph, self._output_probe_original)
            except BaseException:
                pass
            self._output_probe_active = False
        if self._compile_worker is not None:
            self._cancel_compile()
            self._status.set_message('close_compile')
            event.ignore()
            return
        if self._agent_worker is not None:
            self._cancel_agent_request()
            self._agent_worker.wait()
            self._agent_worker = None
        if self._source_dirty:
            choice = QMessageBox.question(
                self,
                TRANSLATIONS[self._language]["close_title"],
                TRANSLATIONS[self._language]["close_message"],
                QMessageBox.StandardButton.Save
                | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Save,
            )
            if choice == QMessageBox.StandardButton.Cancel:
                event.ignore()
                return
            if choice == QMessageBox.StandardButton.Save and not self._save_source():
                event.ignore()
                return
        if self._live_diagnostic_worker is not None:
            self._live_diagnostic_worker.wait()
            self._live_diagnostic_worker = None
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.setValue(_GEOMETRY_KEY, self.saveGeometry())
        settings.setValue(_AGENT_SPLITTER_KEY, self._editor_agent_splitter.saveState())
        settings.setValue(_SYMBOLS_SPLITTER_KEY, self._workspace_splitter.saveState())
        settings.endGroup()
        self.closed.emit()
        self._target_health_timer.stop()
        super().closeEvent(event)

    def _build_ui(self) -> None:
        self.setObjectName("dslWindow")
        self.setFont(interface_font())
        self.setStyleSheet(editor_style())
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(6, 3, 6, 3)
        layout.setSpacing(3)
        self._toolbar_container = QWidget()
        self._toolbar_container.setObjectName("editorToolbar")
        self._toolbar_container.setFixedHeight(26)
        toolbar = QHBoxLayout(self._toolbar_container)
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(2)
        self._compile_button = QPushButton("Compile")
        self._compile_button.setObjectName("compileButton")
        self._compile_button.clicked.connect(self._schedule_compile)
        self._compile_button.installEventFilter(self)
        toolbar.addWidget(self._compile_button)
        self._save_button = QPushButton("Save")
        save_button = self._save_button
        save_button.setToolTip("Save DSL source into this function graph")
        save_button.clicked.connect(self._save_source)
        toolbar.addWidget(save_button)
        self._graph_tabs = QTabBar()
        self._graph_tabs.setObjectName("graphTabs")
        self._graph_tabs.setExpanding(False)
        self._graph_tabs.setMovable(True)
        self._graph_tabs.setTabsClosable(True)
        self._graph_tabs.tabCloseRequested.connect(self._close_graph_tab)
        self._graph_tabs.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._graph_tabs.customContextMenuRequested.connect(self._show_graph_tab_menu)
        self._graph_tabs.currentChanged.connect(self._select_graph_tab)
        toolbar.addWidget(self._graph_tabs, 1)
        self._preview_button = QPushButton("Preview")
        preview_button = self._preview_button
        preview_button.setToolTip("Validate and preview the generated Designer node count")
        preview_button.clicked.connect(self._preview_graph)
        toolbar.addWidget(preview_button)
        self._symbols_toggle = QToolButton()
        self._symbols_toggle.setText("Symbols")
        self._symbols_toggle.setCheckable(True)
        self._symbols_toggle.setToolTip("Show declared variables")
        self._symbols_toggle.toggled.connect(self._set_symbols_visible)
        self._restore_button = QAction("Restore successful", self)
        restore_successful_button = self._restore_button
        restore_successful_button.setText("Restore successful")
        restore_successful_button.setToolTip("Replace the editor contents with the last successful source")
        restore_successful_button.triggered.connect(self._restore_last_successful_source)
        self._more_button = QToolButton()
        self._more_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        # Window-owned actions survive menu cleanup by the host and PySide GC.
        self._more_menu = QMenu(self)
        self._find_action = QAction("Find / Replace", self)
        self._find_action.triggered.connect(self._focus_find)
        self._help_action = QAction("Help", self)
        self._help_action.triggered.connect(self._show_help)
        self._about_action = QAction("About", self)
        self._about_action.triggered.connect(self._show_about)
        self._mcp_action = QAction("MCP Configuration", self)
        self._mcp_action.triggered.connect(self._show_mcp_dialog)
        self._more_menu.addActions([self._find_action, self._restore_button])
        self._more_menu.addSeparator()
        self._more_menu.addActions([self._mcp_action, self._help_action, self._about_action])
        self._more_button.setMenu(self._more_menu)
        toolbar.addWidget(self._more_button)
        language_button = QToolButton()
        self._language_button = language_button
        language_button.clicked.connect(self._toggle_language)
        language_button.setToolTip(TRANSLATIONS[self._language]["language_tip"])
        toolbar.addStretch()
        toolbar.addWidget(self._symbols_toggle)
        self._agent_toolbar_button = QToolButton()
        self._agent_toolbar_button.setCheckable(True)
        self._agent_toolbar_button.toggled.connect(self._set_agent_visible)
        toolbar.addWidget(self._agent_toolbar_button)
        toolbar.addWidget(language_button)
        for index in range(toolbar.count()):
            widget = toolbar.itemAt(index).widget()
            if widget is not None:
                widget.setFixedHeight(24)
        layout.addWidget(self._toolbar_container)

        self._find_bar = QWidget()
        self._find_bar.setVisible(False)
        find_layout = QHBoxLayout(self._find_bar)
        find_layout.setContentsMargins(0, 0, 0, 0)
        self._find_label = QLabel("Find")
        find_layout.addWidget(self._find_label)
        self._find_input = QLineEdit()
        self._find_input.setPlaceholderText("Find text")
        self._find_input.returnPressed.connect(self._find_next)
        find_layout.addWidget(self._find_input)
        self._find_next_button = QPushButton("Next")
        find_next_button = self._find_next_button
        find_next_button.clicked.connect(self._find_next)
        find_layout.addWidget(find_next_button)
        self._replace_label = QLabel("Replace")
        find_layout.addWidget(self._replace_label)
        self._replace_input = QLineEdit()
        self._replace_input.setPlaceholderText("Replacement")
        find_layout.addWidget(self._replace_input)
        self._replace_button = QPushButton("Replace")
        replace_button = self._replace_button
        replace_button.clicked.connect(self._replace_current)
        find_layout.addWidget(replace_button)
        self._replace_all_button = QPushButton("All")
        replace_all_button = self._replace_all_button
        replace_all_button.clicked.connect(self._replace_all)
        find_layout.addWidget(replace_all_button)
        close_find_button = QToolButton()
        self._close_find_button = close_find_button
        close_find_button.setText("\u00d7")
        close_find_button.setToolTip("Close find and replace")
        close_find_button.clicked.connect(self._hide_find_bar)
        find_layout.addWidget(close_find_button)
        layout.addWidget(self._find_bar)

        editor_area = QHBoxLayout()
        symbols_container = QWidget()
        self._symbols_container = symbols_container
        symbols_container.setObjectName("symbolsContainer")
        symbols_container.setMinimumWidth(180)
        symbols_container.setMaximumWidth(360)
        symbols_container.setVisible(False)
        symbols_layout = QVBoxLayout(symbols_container)
        symbols_layout.setContentsMargins(0, 0, 0, 0)
        symbols_layout.setSpacing(0)
        symbols_header = QWidget()
        symbols_header.setObjectName("panelHeader")
        symbols_header.setFixedHeight(26)
        symbols_heading = QHBoxLayout(symbols_header)
        symbols_heading.setContentsMargins(8, 2, 3, 2)
        self._symbols_title = QLabel()
        self._symbols_title.setObjectName("panelTitle")
        symbols_heading.addWidget(self._symbols_title)
        symbols_heading.addStretch()
        self._symbols_close = QToolButton()
        self._symbols_close.setText("×")
        self._symbols_close.setFixedSize(20, 20)
        self._symbols_close.clicked.connect(lambda: self._symbols_toggle.setChecked(False))
        symbols_heading.addWidget(self._symbols_close)
        symbols_layout.addWidget(symbols_header)
        self._symbols_panel = QTreeWidget()
        self._symbols_panel.setColumnCount(3)
        self._symbols_panel.setRootIsDecorated(False)
        self._symbols_panel.setIndentation(0)
        self._symbols_panel.header().setStretchLastSection(False)
        self._symbols_panel.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._symbols_panel.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self._symbols_panel.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._symbols_panel.itemClicked.connect(self._activate_symbol)
        symbols_layout.addWidget(self._symbols_panel, stretch=1)
        self._workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._workspace_splitter.setHandleWidth(1)
        self._workspace_splitter.setChildrenCollapsible(False)
        self._workspace_splitter.addWidget(symbols_container)

        self._editor = DslCodeEditor()
        self._editor.setObjectName("dslEditor")
        self._editor.setFont(code_font())
        self._editor.setMinimumWidth(280)
        self._editor.setPlainText(DEFAULT_SOURCE)
        self._editor.document().modificationChanged.connect(self._on_source_modified)
        self._editor.cursorPositionChanged.connect(self._update_cursor_status)
        self._editor.textChanged.connect(self._refresh_symbols)
        self._editor.textChanged.connect(self._schedule_live_diagnostics)
        self._editor.textChanged.connect(self._refresh_agent_result_card)
        self._editor_agent_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._editor_agent_splitter.setHandleWidth(1)
        self._editor_agent_splitter.setObjectName("editorAgentSplitter")
        self._editor_agent_splitter.setChildrenCollapsible(False)
        editor_container = QWidget()
        editor_container.setObjectName("editorContainer")
        editor_layout = QVBoxLayout(editor_container)
        editor_layout.setContentsMargins(0, 0, 0, 0)
        editor_layout.setSpacing(0)
        editor_header = QWidget()
        editor_header.setObjectName("panelHeader")
        editor_header.setFixedHeight(26)
        editor_heading = QHBoxLayout(editor_header)
        editor_heading.setContentsMargins(8, 2, 8, 2)
        self._source_title = QLabel()
        self._source_title.setObjectName("panelTitle")
        self._source_state = QLabel()
        editor_heading.addWidget(self._source_title)
        editor_heading.addStretch()
        editor_heading.addWidget(self._source_state)
        editor_layout.addWidget(editor_header)
        editor_layout.addWidget(self._editor, 1)
        self._editor_agent_splitter.addWidget(editor_container)
        self._agent_panel = QWidget()
        self._agent_panel.setMinimumWidth(330)
        agent_layout = QVBoxLayout(self._agent_panel)
        agent_layout.setContentsMargins(0, 0, 0, 0)
        self._agent_panel.setObjectName("agentPanel")
        agent_header_container = QWidget()
        agent_header_container.setObjectName("panelHeader")
        agent_header_container.setFixedHeight(26)
        agent_header = QHBoxLayout(agent_header_container)
        agent_header.setContentsMargins(8, 2, 3, 2)
        agent_header.setSpacing(4)
        self._agent_title = QLabel("Agent")
        self._agent_title.setObjectName("agentTitle")
        agent_header.addWidget(self._agent_title)
        self._agent_status = TranslatedLabel(TRANSLATIONS, self._language)
        self._agent_status.setObjectName("agentStatus")
        self._agent_status.setWordWrap(True)
        self._agent_status.setContentsMargins(12, 4, 12, 6)
        self._agent_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self._agent_model_label = TranslatedLabel(TRANSLATIONS, self._language, elide=True)
        self._agent_model_label.setObjectName("agentModel")
        agent_header.addWidget(self._agent_model_label, 1)
        self._agent_new_chat_button = QToolButton()
        self._agent_new_chat_button.setFixedHeight(20)
        self._agent_new_chat_button.clicked.connect(self._new_agent_chat)
        agent_header.addWidget(self._agent_new_chat_button)
        self._agent_settings_button = QToolButton()
        self._agent_settings_button.setText("...")
        self._agent_settings_button.setFixedSize(20, 20)
        self._agent_settings_button.clicked.connect(self._show_agent_settings)
        agent_header.addWidget(self._agent_settings_button)
        self._agent_button = QToolButton()
        self._agent_button.setText("×")
        self._agent_button.setFixedSize(20, 20)
        self._agent_button.clicked.connect(lambda: self._set_agent_visible(False))
        agent_header.addWidget(self._agent_button)
        agent_layout.addWidget(agent_header_container)
        self._agent_target_label = QLabel()
        self._agent_target_label.setWordWrap(True)
        self._agent_target_label.setTextFormat(Qt.TextFormat.PlainText)
        self._agent_target_label.setContentsMargins(12, 4, 12, 4)
        agent_layout.addWidget(self._agent_target_label)
        agent_layout.addWidget(self._agent_status)
        self._agent_messages_view = QScrollArea()
        self._agent_messages_view.setObjectName("agentMessages")
        self._agent_messages_view.setWidgetResizable(True)
        self._agent_messages_view.setFrameShape(QFrame.Shape.NoFrame)
        agent_scrollbar = self._agent_messages_view.verticalScrollBar()
        agent_scrollbar.sliderPressed.connect(self._stop_following_agent_messages)
        agent_scrollbar.valueChanged.connect(self._update_agent_follow_state)
        self._agent_messages_container = QWidget()
        self._agent_messages_container.setObjectName("agentMessagesContainer")
        self._agent_messages_layout = QVBoxLayout(self._agent_messages_container)
        self._agent_messages_layout.setContentsMargins(8, 4, 8, 4)
        self._agent_messages_layout.setSpacing(8)
        self._agent_messages_layout.addStretch()
        self._agent_empty_state = QLabel()
        self._agent_empty_state.setObjectName("agentEmptyState")
        self._agent_empty_state.setWordWrap(True)
        self._agent_empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._agent_empty_state.setStyleSheet("color: #a6a6a6; padding: 20px;")
        self._agent_messages_layout.insertWidget(0, self._agent_empty_state)
        self._agent_messages_view.setWidget(self._agent_messages_container)
        agent_layout.addWidget(self._agent_messages_view, stretch=1)
        self._agent_new_messages_button = QToolButton()
        self._agent_new_messages_button.setObjectName("agentNewMessages")
        self._agent_new_messages_button.clicked.connect(self._scroll_agent_messages_to_bottom)
        self._agent_new_messages_button.setVisible(False)
        agent_layout.addWidget(self._agent_new_messages_button)
        self._agent_result_card = QWidget()
        self._agent_result_card.setObjectName("agentResultCard")
        self._agent_result_card.setVisible(False)
        result_layout = QVBoxLayout(self._agent_result_card)
        result_layout.setContentsMargins(11, 9, 11, 9)
        self._agent_result_title = QLabel()
        result_layout.addWidget(self._agent_result_title)
        self._agent_result_detail = QLabel()
        self._agent_result_detail.setWordWrap(True)
        result_layout.addWidget(self._agent_result_detail)
        agent_result_actions = QHBoxLayout()
        self._agent_diff_button = QToolButton()
        self._agent_diff_button.clicked.connect(self._show_agent_diff)
        agent_result_actions.addWidget(self._agent_diff_button)
        self._agent_apply_button = QToolButton()
        self._agent_apply_button.clicked.connect(self._apply_agent_candidate)
        agent_result_actions.addWidget(self._agent_apply_button)
        self._agent_compile_button = QToolButton()
        self._agent_compile_button.clicked.connect(self._compile)
        agent_result_actions.addWidget(self._agent_compile_button)
        self._agent_undo_button = QToolButton()
        self._agent_undo_button.clicked.connect(self._undo_agent_result)
        agent_result_actions.addWidget(self._agent_undo_button)
        self._agent_copy_repair_button = QToolButton()
        self._agent_copy_repair_button.clicked.connect(self._copy_agent_repair_prompt)
        agent_result_actions.addWidget(self._agent_copy_repair_button)
        agent_result_actions.addStretch()
        result_layout.addLayout(agent_result_actions)
        self._agent_messages_layout.insertWidget(self._agent_messages_layout.count() - 1, self._agent_result_card)
        self._agent_input_container = QWidget()
        self._agent_input_container.setObjectName("agentInputContainer")
        input_layout = QVBoxLayout(self._agent_input_container)
        input_layout.setContentsMargins(12, 10, 12, 10)
        input_layout.setSpacing(8)
        self._agent_input = QPlainTextEdit()
        self._agent_input.setObjectName("agentInput")
        self._agent_input.setFixedHeight(88)
        self._agent_input.textChanged.connect(self._refresh_agent_send_state)
        input_layout.addWidget(self._agent_input)
        agent_submit = QHBoxLayout()
        self._agent_reasoning_effort = QComboBox()
        self._agent_reasoning_effort.addItem("None", "")
        self._agent_reasoning_effort.addItem("Low", "low")
        self._agent_reasoning_effort.addItem("Medium", "medium")
        self._agent_reasoning_effort.addItem("High", "high")
        self._agent_reasoning_effort.currentIndexChanged.connect(self._save_agent_reasoning_effort)
        agent_submit.addWidget(self._agent_reasoning_effort)
        self._agent_mode = QComboBox()
        self._agent_mode.addItem("Edit", "edit")
        self._agent_mode.addItem("Explain", "explain")
        agent_submit.addWidget(self._agent_mode)
        self._agent_auto_apply = QCheckBox()
        self._agent_auto_apply.setChecked(AgentSettings.load_auto_apply())
        self._agent_auto_apply.toggled.connect(AgentSettings.save_auto_apply)
        input_layout.addWidget(self._agent_auto_apply)
        agent_submit.addStretch()
        self._agent_send_button = QPushButton()
        self._agent_send_button.setObjectName("agentSend")
        self._agent_send_button.clicked.connect(self._send_agent_message)
        agent_submit.addWidget(self._agent_send_button)
        self._agent_stop_button = QPushButton()
        self._agent_stop_button.clicked.connect(self._cancel_agent_request)
        self._agent_stop_button.setVisible(False)
        agent_submit.addWidget(self._agent_stop_button)
        input_layout.addLayout(agent_submit)
        self._agent_token_label = QLabel()
        self._agent_token_label.setObjectName("agentTokenEstimate")
        self._agent_token_label.setVisible(False)
        self._agent_shortcut_label = QLabel()
        self._agent_shortcut_label.setObjectName("agentShortcut")
        input_layout.addWidget(self._agent_shortcut_label)
        input_layout.addWidget(self._agent_token_label)
        agent_layout.addWidget(self._agent_input_container)
        self._editor_agent_splitter.addWidget(self._agent_panel)
        self._editor_agent_splitter.setStretchFactor(0, 65)
        self._editor_agent_splitter.setStretchFactor(1, 35)
        self._editor_agent_splitter.setSizes((624, 336))
        self._agent_panel.setVisible(False)
        self._workspace_splitter.addWidget(self._editor_agent_splitter)
        self._workspace_splitter.setStretchFactor(0, 0)
        self._workspace_splitter.setStretchFactor(1, 1)
        self._workspace_splitter.setSizes([220, 720])
        editor_area.addWidget(self._workspace_splitter, stretch=1)
        layout.addLayout(editor_area, stretch=1)

        self._compile_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        self._compile_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._compile_shortcut.activated.connect(self._compile)
        self._save_shortcut = QShortcut(QKeySequence("Ctrl+S"), self)
        self._save_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._save_shortcut.activated.connect(self._save_source)
        self._find_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._find_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._find_shortcut.activated.connect(self._focus_find)
        self._replace_shortcut = QShortcut(QKeySequence("Ctrl+H"), self)
        self._replace_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._replace_shortcut.activated.connect(self._focus_replace)
        self._goto_line_shortcut = QShortcut(QKeySequence("Ctrl+G"), self)
        self._goto_line_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._goto_line_shortcut.activated.connect(self._goto_line)
        self._rename_shortcut = QShortcut(QKeySequence("F2"), self)
        self._rename_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._rename_shortcut.activated.connect(self._rename_symbol)
        self._next_diagnostic_shortcut = QShortcut(QKeySequence("F8"), self)
        self._next_diagnostic_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._next_diagnostic_shortcut.activated.connect(lambda: self._jump_diagnostic(1))
        self._previous_diagnostic_shortcut = QShortcut(QKeySequence("Shift+F8"), self)
        self._previous_diagnostic_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._previous_diagnostic_shortcut.activated.connect(lambda: self._jump_diagnostic(-1))
        self._format_shortcut = QShortcut(QKeySequence("Ctrl+Shift+I"), self)
        self._format_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._format_shortcut.activated.connect(self._format_source)
        self._symbols_shortcut = QShortcut(QKeySequence("Ctrl+Shift+O"), self)
        self._symbols_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._symbols_shortcut.activated.connect(self._toggle_symbols)
        self._agent_send_shortcut = QShortcut(QKeySequence("Ctrl+Shift+Return"), self)
        self._agent_send_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._agent_send_shortcut.activated.connect(self._send_agent_message)
        self._zoom_in_shortcut = QShortcut(QKeySequence("Ctrl++"), self)
        self._zoom_in_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._zoom_in_shortcut.activated.connect(lambda: self._change_editor_zoom(1))
        self._zoom_out_shortcut = QShortcut(QKeySequence("Ctrl+-"), self)
        self._zoom_out_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._zoom_out_shortcut.activated.connect(lambda: self._change_editor_zoom(-1))
        self._zoom_reset_shortcut = QShortcut(QKeySequence("Ctrl+0"), self)
        self._zoom_reset_shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        self._zoom_reset_shortcut.activated.connect(self._reset_editor_zoom)
        self._status = TranslatedLabel(TRANSLATIONS, self._language, elide=True)
        self._status.set_message("ready")
        self._status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._cursor_status = QLabel("Ln 1, Col 1")
        self._cursor_status.setObjectName("cursorStatus")
        self._diagnostics_summary = QToolButton()
        self._diagnostics_summary.setCheckable(True)
        self._diagnostics_summary.clicked.connect(self._toggle_diagnostics_panel)
        self._log_toggle = QToolButton()
        self._log_toggle.setText("Log")
        self._log_toggle.setCheckable(True)
        self._log_toggle.toggled.connect(self._set_log_visible)
        diagnostics_status = QHBoxLayout()
        diagnostics_status.addWidget(self._cursor_status)
        diagnostics_status.addWidget(self._diagnostics_summary)
        diagnostics_status.addWidget(self._log_toggle)
        diagnostics_status.addStretch()
        status_bar = QWidget()
        status_bar.setObjectName("statusBar")
        status_top = QHBoxLayout(status_bar)
        status_top.setContentsMargins(0, 4, 0, 0)
        status_top.addWidget(self._status, stretch=1)
        status_top.addLayout(diagnostics_status)
        self._context_button = QToolButton()
        self._context_button.clicked.connect(self._show_context_popup)
        status_top.addWidget(self._context_button)
        self._context_popup = QFrame(self, Qt.WindowType.Popup)
        self._context_popup.setObjectName("graphContextPopup")
        popup_layout = QVBoxLayout(self._context_popup)
        popup_layout.setContentsMargins(1, 1, 1, 1)
        popup_layout.setSpacing(0)
        popup_header = QWidget()
        popup_header.setObjectName("panelHeader")
        popup_header.setFixedHeight(26)
        popup_heading = QHBoxLayout(popup_header)
        popup_heading.setContentsMargins(8, 2, 8, 2)
        self._context_title = QLabel()
        self._context_title.setObjectName("panelTitle")
        popup_heading.addWidget(self._context_title)
        popup_layout.addWidget(popup_header)
        expected_context = QVBoxLayout()
        expected_context.setContentsMargins(10, 8, 10, 8)
        expected_context.setSpacing(8)
        popup_layout.addLayout(expected_context)
        self._expected_output_types = TranslatedLabel(TRANSLATIONS, self._language)
        self._expected_output_types.set_message("output_probing")
        self._expected_output_types.setObjectName("expectedOutputTypes")
        self._expected_output_types.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        expected_context.addWidget(self._expected_output_types, alignment=Qt.AlignmentFlag.AlignLeft)
        expected_inputs = QHBoxLayout()
        self._expected_inputs_label = QLabel("Detected inputs:")
        self._expected_inputs_label.setObjectName("expectedInputsLabel")
        expected_inputs.addWidget(self._expected_inputs_label)
        self._pos_input_status = QLabel()
        self._pos_input_status.setObjectName("posInputStatus")
        self._pos_input_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        expected_inputs.addWidget(self._pos_input_status)
        self._sampling_input_status = QLabel()
        self._sampling_input_status.setObjectName("samplingInputStatus")
        self._sampling_input_status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        expected_inputs.addWidget(self._sampling_input_status)
        expected_context.addLayout(expected_inputs)
        layout.addWidget(status_bar)
        self._diagnostics_panel = QListWidget()
        self._diagnostics_panel.setObjectName("diagnosticsPanel")
        self._diagnostics_panel.setMaximumHeight(96)
        self._diagnostics_panel.setStyleSheet(
            "QListWidget#diagnosticsPanel { background-color: #252525; }"
        )
        self._diagnostics_panel.setVisible(False)
        self._diagnostics_panel.itemActivated.connect(self._activate_diagnostic)
        self._diagnostics_panel.itemClicked.connect(self._activate_diagnostic)
        layout.addWidget(self._diagnostics_panel)
        self._log_container = QWidget()
        log_layout = QVBoxLayout(self._log_container)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_toolbar = QHBoxLayout()
        self._errors_only_toggle = QToolButton()
        self._errors_only_toggle.setText("Errors only")
        self._errors_only_toggle.setCheckable(True)
        self._errors_only_toggle.setToolTip("Show only errors in Diagnostics")
        self._errors_only_toggle.toggled.connect(self._refresh_diagnostics_panel)
        log_toolbar.addWidget(self._errors_only_toggle)
        clear_log_button = QToolButton()
        self._clear_log_button = clear_log_button
        clear_log_button.setText("Clear log")
        clear_log_button.setToolTip("Clear compilation log")
        clear_log_button.clicked.connect(lambda: self._log_panel.clear())
        log_toolbar.addWidget(clear_log_button)
        copy_diagnostics_button = QToolButton()
        self._copy_diagnostics_button = copy_diagnostics_button
        copy_diagnostics_button.setText("Copy diagnostics")
        copy_diagnostics_button.setToolTip("Copy diagnostics and source locations to the clipboard")
        copy_diagnostics_button.clicked.connect(self._copy_diagnostics)
        log_toolbar.addWidget(copy_diagnostics_button)
        copy_graph_button = QToolButton()
        self._copy_graph_button = copy_graph_button
        copy_graph_button.setText("Copy Graph IR")
        copy_graph_button.setToolTip("Copy the last successful Graph IR as JSON")
        copy_graph_button.clicked.connect(self._copy_graph_ir)
        log_toolbar.addWidget(copy_graph_button)
        log_toolbar.addStretch()
        log_layout.addLayout(log_toolbar)
        self._log_panel = QPlainTextEdit()
        self._log_panel.setReadOnly(True)
        self._log_panel.setMaximumHeight(130)
        log_layout.addWidget(self._log_panel)
        self._log_container.setVisible(False)
        layout.addWidget(self._log_container)
        self.setCentralWidget(central)
        self.setMinimumSize(760, 520)
        editor_palette = self._editor.palette()
        editor_palette.setColor(QPalette.ColorRole.Base, "#252525")
        editor_palette.setColor(QPalette.ColorRole.Text, "#D6D6D6")
        editor_palette.setColor(QPalette.ColorRole.Window, "#252525")
        editor_palette.setColor(QPalette.ColorRole.WindowText, "#D6D6D6")
        editor_palette.setColor(QPalette.ColorRole.Highlight, "#3E5F8A")
        editor_palette.setColor(QPalette.ColorRole.HighlightedText, "#FFFFFF")
        editor_palette.setColor(QPalette.ColorRole.AlternateBase, "#252525")
        self._editor.setPalette(editor_palette)
        self._refresh_symbols()
        self._update_cursor_status()
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(450)
        self._live_timer.timeout.connect(self._run_live_diagnostics)
        self._apply_language()

    def _show_context_popup(self) -> None:
        self._context_popup.adjustSize()
        anchor = self._context_button.mapToGlobal(self._context_button.rect().topRight())
        screen = self.screen().availableGeometry()
        self._context_popup.move(
            max(screen.left(), min(anchor.x() - self._context_popup.width(), screen.right() - self._context_popup.width())),
            max(screen.top(), anchor.y() - self._context_popup.height()),
        )
        self._context_popup.show()

    def _toggle_language(self) -> None:
        self._language = "zh" if self._language == "en" else "en"
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        settings.setValue(_LANGUAGE_KEY, self._language)
        settings.endGroup()
        self._apply_language()

    def _apply_language(self) -> None:
        text = TRANSLATIONS[self._language]
        for label in self.findChildren(TranslatedLabel):
            label.set_language(self._language)
        self._editor.set_language(self._language)
        self.setWindowTitle(text["window_title"] + (" *" if self._source_dirty else ""))
        self._compile_button.setText(text["compile"])
        self._save_button.setText(text["save"])
        self._preview_button.setText(text["preview"])
        self._log_toggle.setText(text["log"])
        self._restore_button.setText(text["restore"])
        self._more_button.setText(text["more"])
        self._find_action.setText(text["find_replace"])
        self._help_action.setText(text["help"])
        self._about_action.setText(text["about"])
        self._mcp_action.setText(text["mcp_configuration"])
        if self._language_button is not None:
            self._language_button.setText(text["language"])
        if self._agent_toolbar_button is not None:
            self._agent_toolbar_button.setText(text["agent"])
            self._agent_toolbar_button.setToolTip(text["agent_panel_tip"])
        self._find_label.setText(text["find"])
        self._find_next_button.setText(text["next"])
        self._replace_label.setText(text["replace"])
        self._replace_button.setText(text["replace"])
        self._replace_all_button.setText(text["all"])
        self._find_input.setPlaceholderText(text["find_placeholder"])
        self._replace_input.setPlaceholderText(text["replace_placeholder"])
        self._close_find_button.setToolTip(text["close_find"])
        self._symbols_toggle.setToolTip(text["show_variables"])
        self._symbols_toggle.setText(text["symbols"])
        self._symbols_title.setText(text["symbols"])
        self._symbols_panel.setHeaderLabels([text["symbol_name"], text["symbol_type"], text["symbol_location"]])
        self._symbols_close.setToolTip(text["hide_panel"])
        self._agent_button.setToolTip(text["hide_panel"])
        self._source_title.setText(text["source_title"])
        self._source_state.setText(text["source_modified"] if self._source_dirty else text["source_saved"])
        self._context_button.setText(text["graph_context"])
        self._context_title.setText(text["graph_context"])
        self._log_toggle.setToolTip(text["show_log"])
        self._save_button.setToolTip(text["save_tip"])
        self._preview_button.setToolTip(text["preview_tip"])
        self._restore_button.setToolTip(text["restore_tip"])
        self._help_action.setToolTip(text["help_tip"])
        self._about_action.setToolTip(text["about_tip"])
        self._errors_only_toggle.setText(text["errors_only"])
        self._errors_only_toggle.setToolTip(text["diagnostics_tip"])
        self._clear_log_button.setText(text["clear_log"])
        self._clear_log_button.setToolTip(text["clear_log_tip"])
        self._copy_diagnostics_button.setText(text["copy_diagnostics"])
        self._copy_diagnostics_button.setToolTip(text["copy_diagnostics_tip"])
        self._copy_graph_button.setText(text["copy_graph_ir"])
        self._copy_graph_button.setToolTip(text["copy_graph_tip"])
        self._agent_title.setText(text["agent"])
        self._agent_new_chat_button.setText(text["agent_new_chat"])
        self._agent_reasoning_effort.setToolTip(text["agent_reasoning_effort"])
        self._agent_reasoning_effort.blockSignals(True)
        for index, key in enumerate(("reasoning_none", "reasoning_low", "reasoning_medium", "reasoning_high")):
            self._agent_reasoning_effort.setItemText(index, text[key])
        self._agent_reasoning_effort.blockSignals(False)
        self._agent_auto_apply.setText(text["agent_auto_apply"])
        self._agent_mode.setItemText(0, text["agent_mode_edit"])
        self._agent_mode.setItemText(1, text["agent_mode_explain"])
        self._agent_shortcut_label.setText(text["agent_shortcut"])
        self._agent_compile_button.setText(text["agent_compile"])
        self._agent_undo_button.setText(text["agent_undo"])
        self._agent_diff_button.setText(text["agent_view_diff"])
        self._agent_apply_button.setText(text["agent_apply"])
        self._agent_copy_repair_button.setText(text["agent_copy_repair"])
        if not self._output_probe_active and self._expected_output_types._message is not None and self._expected_output_types._message[0] == "expected_output_types":
            self._expected_output_types.set_message("expected_output_types", types=", ".join(self._output_probe_allowed) or text["none"])
        self._expected_inputs_label.setText(text["expected_inputs"])
        self._agent_input.setPlaceholderText(text["agent_input"])
        self._agent_send_button.setText(text["agent_send"])
        self._agent_stop_button.setText(text["agent_stop"])
        self._agent_settings_button.setToolTip(text["agent_configure"])
        if self._agent_worker is None:
            self._refresh_agent_header(reset_status=False)
        if hasattr(self, "_pos_probe_available"):
            self._refresh_function_capability_status()
        self._refresh_agent_reasoning_label()
        self._refresh_agent_token_estimate()
        self._refresh_agent_result_card()
        self._agent_new_messages_button.setText(text["agent_new_messages"])
        if hasattr(self, "_agent_empty_state"):
            self._agent_empty_state.setText(
                "Describe a DSL change or ask about diagnostics."
                if self._language == "en"
                else "描述要修改的 DSL，或询问当前诊断。"
            )
            self._refresh_agent_empty_state()
        self._refresh_agent_card_language()
        self._update_cursor_status()
        self._refresh_symbols()
        self._editor.set_diagnostics(self._display_diagnostics())
        self._refresh_diagnostics_panel()
        if self._status._message is None and 0 <= self._diagnostic_index < len(self._diagnostics):
            self._show_diagnostic_status(self._diagnostics[self._diagnostic_index])

    def _show_about(self) -> None:
        dialog = _AboutDialog(self, self._language)
        dialog.exec()

    def _show_help(self) -> None:
        dialog = QDialog(self)
        dialog.setObjectName("dslHelpWindow")
        dialog.setFont(interface_font())
        text = TRANSLATIONS[self._language]
        dialog.setWindowTitle(text["help_title"])
        dialog.resize(1000, 700)
        dialog.setMinimumSize(760, 520)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        search = QLineEdit(dialog)
        search.setObjectName("helpSearch")
        search.setPlaceholderText("搜索当前栏目中的函数、用法或示例" if self._language == "zh" else "Search this section for functions, usage, or examples")
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        content = QSplitter(Qt.Orientation.Horizontal, dialog)
        sections = QListWidget(content)
        browser = QTextBrowser(content)
        browser.setOpenExternalLinks(False)
        sections.setMinimumWidth(170)
        sections.setMaximumWidth(195)
        sections.setObjectName("helpSections")
        sections.setSpacing(2)
        sections.setUniformItemSizes(True)
        browser.setObjectName("helpBrowser")
        dialog.setStyleSheet(
            "QDialog#dslHelpWindow { background: #2b2b2b; color: #d6d6d6; }"
            "QDialog#dslHelpWindow QLabel { color: #bdbdbd; font-size: 10pt; background: transparent; }"
            "QDialog#dslHelpWindow QLineEdit { min-height: 30px; padding: 2px 10px; background: #252525; color: #ddd; border: 1px solid #444; border-radius: 3px; font-size: 10pt; }"
            "QDialog#dslHelpWindow QLineEdit:focus { border-color: #777; }"
            "QDialog#dslHelpWindow QListWidget#helpSections { background: #2b2b2b; color: #bdbdbd; border: none; padding: 0; font-size: 10pt; }"
            "QDialog#dslHelpWindow QListWidget#helpSections::item { min-height: 26px; padding: 5px 10px; }"
            "QDialog#dslHelpWindow QListWidget#helpSections::item:selected { background: #404040; color: #fff; border-radius: 3px; }"
            "QDialog#dslHelpWindow QTextBrowser#helpBrowser { background: #292929; color: #d6d6d6; border: 1px solid #404040; font-size: 11pt; selection-background-color: #42678a; }"
            "QDialog#dslHelpWindow QComboBox { background: #252525; color: #ddd; border: 1px solid #444; border-radius: 3px; padding: 4px 8px; font-size: 10pt; }"
            "QDialog#dslHelpWindow QPushButton { min-height: 26px; padding: 3px 12px; font-size: 10pt; }"
        )
        reading_font = interface_font()
        reading_font.setPointSizeF(11)
        browser.document().setDefaultFont(reading_font)
        browser.document().setDocumentMargin(22)
        content.addWidget(sections)
        content.addWidget(browser)
        content.setSizes([180, 780])
        content.setChildrenCollapsible(False)
        content.setStretchFactor(1, 1)
        layout.addWidget(content, stretch=1)
        example_bar = QWidget(dialog)
        example_row = QHBoxLayout(example_bar)
        example_row.setContentsMargins(0, 0, 0, 0)
        example_label = QLabel("选择示例：" if self._language == "zh" else "Example:")
        example_selector = QComboBox(example_bar)
        example_selector.setObjectName("helpExampleSelector")
        example_selector.addItems(list(EXAMPLE_TITLES[name][0 if self._language == "zh" else 1] for name in HELP_EXAMPLES))
        load_button = QPushButton(text["load_example"], example_bar)
        copy_button = QPushButton("复制代码" if self._language == "zh" else "Copy code", example_bar)
        copy_button.setToolTip("复制当前示例代码" if self._language == "zh" else "Copy the selected example")
        example_row.addWidget(example_label)
        example_row.addWidget(example_selector, stretch=1)
        example_row.addWidget(copy_button)
        example_row.addWidget(load_button)
        layout.addWidget(example_bar)
        result_label = QLabel(example_bar)
        result_label.setStyleSheet("color: #9fa9b4; padding-left: 4px;")
        layout.insertWidget(1, result_label)

        section_names = (
            ("快速开始", "Quick start"),
            ("功能介绍", "Plugin capabilities"),
            ("语法参考", "Syntax reference"),
            ("支持的函数", "Supported functions"),
            ("快捷功能", "Shortcuts"),
            ("示例库", "Example library"),
            ("MCP 与多图", "MCP and graph tabs"),
        )
        sections.addItems([names[0 if self._language == "zh" else 1] for names in section_names])

        def render() -> None:
            index = sections.currentRow()
            query = search.text().strip().casefold()
            example_key = next(
                (key for key in HELP_EXAMPLES if EXAMPLE_TITLES[key][0 if self._language == "zh" else 1] == example_selector.currentText()),
                next(iter(HELP_EXAMPLES), ""),
            )
            browser.setHtml(self._help_section_html(index, example_key, query))
            matched = not query or query in browser.toPlainText().casefold()
            if not matched:
                browser.setHtml(
                    "<h2>本栏目未找到匹配内容</h2><p>试试其他关键词，或选择左侧的其他栏目。</p>"
                    if self._language == "zh" else "<h2>No match in this section</h2><p>Try another keyword or choose a different section on the left.</p>"
                )
            is_examples = index == 5
            example_bar.setVisible(is_examples)
            result_label.setText(("匹配当前栏目" if matched else "未找到匹配内容") if self._language == "zh" else ("Match in current section" if matched else "No match in current section"))
            result_label.setVisible(bool(query))

        sections.currentRowChanged.connect(lambda _index: render())
        search.textChanged.connect(lambda _value: render())
        example_selector.currentTextChanged.connect(lambda _name: render())
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(HELP_EXAMPLES[next(
            key for key in HELP_EXAMPLES
            if EXAMPLE_TITLES[key][0 if self._language == "zh" else 1] == example_selector.currentText()
        )]))
        load_button.clicked.connect(lambda: (self._editor.setPlainText(HELP_EXAMPLES[next(
            key for key in HELP_EXAMPLES
            if EXAMPLE_TITLES[key][0 if self._language == "zh" else 1] == example_selector.currentText()
        )]), dialog.accept()))
        sections.setCurrentRow(0)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Close).setText("关闭" if self._language == "zh" else "Close")
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _show_mcp_dialog(self) -> None:
        info = self._mcp_connection_info
        dialog = QDialog(self)
        dialog.setWindowTitle("MCP 配置" if self._language == "zh" else "MCP configuration")
        dialog.resize(760, 420)
        layout = QVBoxLayout(dialog)
        intro = QLabel(
            "将下方连接信息复制到支持 Streamable HTTP 的 MCP 客户端或 Agent。"
            "连接期间请保持 Designer 运行。"
            if self._language == "zh" else
            "Copy the details below into an MCP client or Agent that supports Streamable HTTP. "
            "Keep Designer running while connected."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)
        fields = QGridLayout()
        fields.addWidget(QLabel("标准 MCP 地址" if self._language == "zh" else "MCP URL"), 0, 0)
        public_url = QLineEdit(info.get("public_url", ""), dialog)
        public_url.setReadOnly(True)
        fields.addWidget(public_url, 0, 1)
        fields.addWidget(QLabel("令牌" if self._language == "zh" else "Token"), 1, 0)
        token = QLineEdit(info.get("token", ""), dialog)
        token.setReadOnly(True)
        token.setEchoMode(QLineEdit.EchoMode.Password)
        fields.addWidget(token, 1, 1)
        layout.addLayout(fields)
        config_text = QPlainTextEdit(dialog)
        config_text.setReadOnly(True)
        config_text.setPlainText(mcp_connection_config(info))
        layout.addWidget(config_text, stretch=1)
        prompt = mcp_connection_prompt(info)
        actions = QHBoxLayout()
        copy_config = QPushButton("复制 MCP 配置" if self._language == "zh" else "Copy MCP config", dialog)
        copy_prompt = QPushButton("复制 Agent 提示词" if self._language == "zh" else "Copy Agent prompt", dialog)
        copy_token = QPushButton("复制令牌" if self._language == "zh" else "Copy token", dialog)
        actions.addWidget(copy_config)
        actions.addWidget(copy_prompt)
        actions.addWidget(copy_token)
        actions.addStretch(1)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        close.button(QDialogButtonBox.StandardButton.Close).setText("关闭" if self._language == "zh" else "Close")
        close.rejected.connect(dialog.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        copy_config.clicked.connect(lambda: QApplication.clipboard().setText(config_text.toPlainText()))
        copy_prompt.clicked.connect(lambda: QApplication.clipboard().setText(prompt))
        copy_token.clicked.connect(lambda: QApplication.clipboard().setText(info.get("token", "")))
        dialog.exec()

    def _refresh_target_label(self) -> None:
        if not hasattr(self, "_agent_target_label"):
            return
        index = self._graph_tabs.currentIndex()
        name = self._graph_tabs.tabText(index) if index >= 0 else "Function graph"
        state = self._graph_health.get(self._active_graph_key, {})
        invalid = state.get("available") is False
        prefix = "目标图已失效：" if invalid else "当前操作："
        if self._language != "zh":
            prefix = "Unavailable target: " if invalid else "Target: "
        self._agent_target_label.setText(prefix + name)
        self._agent_target_label.setToolTip(str(state.get("reason", "")))

    def _check_target_health(self) -> bool:
        check = getattr(self._api, "graph_health", None)
        if not callable(check):
            return True
        state = check(self._graph, self._active_graph_key)
        if not isinstance(state, dict):
            return True
        self._graph_health[self._active_graph_key] = state
        available = bool(state.get("available"))
        self._compile_button.setEnabled(available)
        self._save_button.setEnabled(available)
        if not available:
            self._pos_probe_timer.stop()
            self._output_probe_active = False
            self._agent_send_button.setEnabled(False)
            if self._agent_worker is not None or self._agent_tool_pending:
                self._cancel_agent_request()
        self._refresh_target_label()
        index = self._graph_tabs.currentIndex()
        if index >= 0:
            if available:
                self._set_graph_tab_tooltip(index, self._active_graph_key)
            else:
                self._graph_tabs.setTabToolTip(index, state.get("reason", ""))
            self._graph_tabs.setTabTextColor(index, QColor("#e46b6b") if not available else self.palette().color(QPalette.ColorRole.WindowText))
        return available

    def _help_section_html(self, index: int, example_name: str, query: str = "") -> str:
        zh = self._language == "zh"

        def tr(chinese: str, english: str) -> str:
            return chinese if zh else english

        # QTextDocument supports a subset of HTML. Use real paragraphs and tables;
        # backgrounds on nested divs can bleed into subsequent text blocks in Qt.
        css = """<style>
            body { color: #d6d6d6; }
            h2 { color: #f2f2f2; font-size: 22px; font-weight: 600; margin: 0 0 14px; }
            h3 { color: #eeeeee; font-size: 16px; font-weight: 600; margin: 24px 0 8px; }
            p { margin: 8px 0 12px; line-height: 150%; }
            p.lead { color: #bdbdbd; margin: 0 0 20px; line-height: 150%; }
            p.muted { color: #aaa; }
            li { margin: 6px 0; line-height: 150%; }
            ul, ol { margin: 8px 0 14px; }
            code { font-family: Consolas, monospace; color: #c5d9e8; }
            pre { font-family: Consolas, monospace; font-size: 13px; color: #dedede;
                  margin: 0; white-space: pre-wrap; line-height: 140%; }
            th { color: #eeeeee; font-weight: 600; }
            td { line-height: 145%; }
            p.signature { font-family: Consolas, monospace; color: #bfd2df; }
        </style>"""

        def code(value: str) -> str:
            return ("<table width='100%' cellspacing='0' cellpadding='12' bgcolor='#202020'>"
                    f"<tr><td><pre>{html.escape(value)}</pre></td></tr></table>")

        def section(title: str, body: str) -> str:
            return f"<h3>{title}</h3>{body}"

        def paragraph(value: str) -> str:
            return f"<p>{value}</p>"

        def bullets(*items: str) -> str:
            return "<ul>" + "".join(f"<li>{item}</li>" for item in items) + "</ul>"

        def table(headers: tuple[str, ...], rows) -> str:
            header = "".join(f"<th align='left' bgcolor='#363636'>{cell}</th>" for cell in headers)
            body = "".join("<tr>" + "".join(f"<td valign='top' bgcolor='{('#292929' if i % 2 == 0 else '#303030')}'>{cell}</td>" for cell in row) + "</tr>" for i, row in enumerate(rows))
            return f"<table width='100%' cellspacing='1' cellpadding='8'><tr>{header}</tr>{body}</table>"

        def page(title: str, lead: str, body: str) -> str:
            return f"<html><head>{css}</head><body><h2>{title}</h2><p class='lead'>{lead}</p>{body}</body></html>"

        if index == 0:
            return page(tr("快速开始", "Quick start"), tr("从一个简单输出开始，检查通过后再生成函数节点。", "Start with a simple output, check it, then generate function nodes."),
                section(tr("1. 打开函数图", "1. Open a function graph"), paragraph(tr("在 Designer 中进入要编辑的函数图，点击该图工具栏上的 <b>DSL</b>。", "Open the function graph you want to edit in Designer, then click <b>DSL</b> on its toolbar.")))
                + section(tr("2. 写入源码", "2. Write your source"), paragraph(tr("先试试下方的浮点数输出。每条语句以分号结束，最后用 <code>return</code> 指定输出。", "Try this float output. End each statement with a semicolon and use <code>return</code> for the output.")) + code("float value = 0.5;\nreturn value;"))
                + section(tr("3. 检查，再编译", "3. Check, then compile"), bullets(
                    tr("点击 <b>Preview</b> 检查错误和预计节点数量；这一步不会修改函数图。", "Click <b>Preview</b> to check errors and the estimated node count. This does not change the graph."),
                    tr("确认无误后点击 <b>Compile</b>（<b>Ctrl+Enter</b>），生成或更新节点。返回值类型须符合当前图要求。", "When ready, click <b>Compile</b> (<b>Ctrl+Enter</b>) to generate or update nodes. The return type must match the graph's requirements.")))
                + section(tr("4. 保存与恢复", "4. Save and recover"), bullets(
                    tr("点击 <b>保存</b>（<b>Ctrl+S</b>）将源码保存到函数图；随后在 Designer 中保存工程。", "Click <b>Save</b> (<b>Ctrl+S</b>) to store source in the graph, then save the package in Designer."),
                    tr("需要回退源码时，使用 <b>更多 → 恢复成功版本</b>。这会替换编辑区内容。", "To recover your last successful source, use <b>More → Restore successful</b>. This replaces the editor contents.")))
                + paragraph(tr("普通代码编辑与编译无需模型 API。", "Code editing and compilation do not require a model API.")))
        if index == 1:
            return page(tr("插件功能", "Plugin capabilities"), tr("编写代码、生成函数图，也可以让 Agent 协助修改。", "Write code, generate a function graph, and use an Agent when you need assistance."),
                section(tr("代码编辑", "Code editing"), bullets(
                    tr("使用语法高亮、补全和函数悬浮提示，减少查找与输入。", "Use syntax highlighting, completion, and function hover help while writing."),
                    tr("通过查找替换、格式化、变量重命名和代码折叠整理源码。", "Organize source with find/replace, formatting, symbol rename, and folding."),
                    tr("点击诊断定位错误；从变量列表跳转到声明位置。", "Navigate to errors from diagnostics and to declarations from the symbols list.")))
                + section(tr("生成与更新节点", "Generate and update nodes"), paragraph(tr("先用 Preview 检查，再用 Compile 写入函数图。重新编译会更新 DSL 创建的节点；手动创建的节点不属于替换范围。", "Use Preview to check, then Compile to write the graph. Recompilation updates DSL-created nodes; hand-authored nodes are outside the replacement scope.")))
                + section("Agent", paragraph(tr("Agent 提供编辑和解释两种模式。在设置中填写兼容模型服务的 Base URL、模型和 API Key，并测试连接。", "Agent provides Edit and Explain modes. Enter your compatible provider's Base URL, model, and API Key in settings, then test the connection.")) + bullets(
                    tr("编辑：描述要修改的效果，查看候选代码或差异，再应用；也可开启自动应用。", "Edit: describe the change, review the candidate or diff, then apply it. Auto-apply is also available."),
                    tr("解释：询问当前代码的作用，不修改源码。", "Explain: ask about the current code without changing it."),
                    tr("需要自行注册模型 API 服务，调用费用另计。当前源码、诊断、输出类型、输入能力及相关会话会发送给所配置的服务。", "Register your own model API service; usage is billed separately. Current source, diagnostics, output types, input capabilities, and relevant chat context are sent to that service.")))
                + section(tr("MCP 与多图编辑", "MCP and multiple graphs"), paragraph(tr("在不同函数图中点击 DSL，即可用标签切换。通过 <b>更多 → MCP 配置</b> 连接外部 Agent，让它读取函数说明、查看指定图源码，并提交修改。详细操作见左侧“MCP 与多图”。", "Click DSL in different function graphs to open tabs. Use <b>More → MCP Configuration</b> to connect an external Agent, read function help and graph source, and submit changes. See “MCP and multiple graphs” for the steps.")))
                + section(tr("使用范围", "Working limits"), paragraph(tr("源码使用明确的类型，并以一个 return 输出结果。采样需要可用且已连接的宿主图像输入；支持范围和语法限制见“语法参考”。编译成功后，仍需在 Designer 中检查实际效果。", "Source uses explicit types and one return value. Sampling needs supported, connected host image inputs; see Syntax reference for limits. After compilation, check the actual result in Designer."))))
        if index == 2:
            types = table((tr("类型", "Type"), tr("用途", "Use")), ((f"<code>{html.escape(name)}</code>", chinese if zh else english) for name, chinese, english in DSL_TYPES))
            variables = table((tr("内置变量", "Built-in"), tr("读取方式", "Accessor")), ((f"<code>{item.name}</code>", f"<code>{html.escape(item.accessor)}</code>") for item in DESIGNER_VARIABLE_HELP))
            yes, no = tr("可用", "Yes"), tr("不可用", "No")
            hosts = table((tr("函数图位置", "Function graph location"), "<code>$pos</code>", tr("图像采样", "Sampling")), (
                ("Pixel processor", yes, yes), ("Value processor", no, yes),
                (tr("FX-Map 内部节点（Quadrant、Iterate、Switch 等）", "Internal FX-Map nodes (Quadrant, Iterate, Switch, etc.)"), yes, yes),
                (tr("FX-Map 外部参数", "Outer FX-Map parameters"), no, no),
                (tr("独立 Function Graph", "Standalone Function Graph"), no, no)))
            return page(tr("语法参考", "Syntax reference"), tr("按类型、输入与表达式查阅。可运行的完整程序见“示例库”。", "Look up types, inputs, and expressions here. Complete programs are in the Example library."),
                section(tr("程序结构", "Program structure"), bullets(
                    tr("声明变量时写明类型并赋予初值；先声明，后使用，不可重复声明。", "Declare each variable with a type and initial value before use. Names cannot be redeclared."),
                    tr("顶层只支持变量声明和一个 <code>return</code>，每条语句以 <code>;</code> 结束。", "At the top level, use declarations and one <code>return</code>. End each statement with <code>;</code>.")) + code("float strength = 0.5;\nreturn strength;"))
                + section(tr("类型", "Types"), types)
                + section(tr("字面量与注释", "Literals and comments"), bullets(
                    tr("可写 <code>true</code> / <code>false</code>、整数、十进制浮点数、科学计数法和双引号字符串。", "Use <code>true</code> / <code>false</code>, integers, decimal floats, scientific notation, and double-quoted strings."),
                    tr("注释支持 <code>// 行注释</code> 和 <code>/* 块注释 */</code>。", "Comments support <code>// line comments</code> and <code>/* block comments */</code>."),
                    tr(r"字符串转义支持 <code>\n</code>、<code>\r</code>、<code>\t</code>、<code>\&quot;</code> 和 <code>\\</code>。", r"String escapes include <code>\n</code>, <code>\r</code>, <code>\t</code>, <code>\&quot;</code>, and <code>\\</code>.")))
                + section(tr("变量与输入", "Variables and inputs"), paragraph(tr("用 <code>get_*</code> 和字符串名称读取函数图输入。内置变量也要通过读取函数访问，不能直接把 <code>$pos</code> 写成表达式。", "Read inputs with <code>get_*</code> and a string name. Built-ins also need an accessor; a bare <code>$pos</code> is not an expression.")) + code('float strength = get_float("strength");\nfloat2 position = get_float2("$pos");') + paragraph(tr("常用内置变量及读取方式：", "Common built-ins and their accessors:")) + variables)
                + section(tr("宿主输入能力", "Host input capabilities"), paragraph(tr("先查看编辑器中的“读取到的输入”，确认当前函数图能使用哪些输入。支持范围如下：", "Check the editor's detected inputs before using host inputs. Supported locations are listed below:")) + hosts + paragraph(tr("允许采样不代表已经连接图像。使用 sample_gray 或 sample_color 前，请在宿主节点上连接对应输入。", "Sampling support does not mean an image is connected. Connect the required host input before using sample_gray or sample_color.")))
                + section(tr("构造器与分量选择（Swizzle）", "Constructors and swizzles"), bullets(
                    tr("向量构造器从左到右拼接参数：不足的分量补零，超过目标维度会报错。float 构造器可转换同维度整数；int 构造器只接受整数。", "Vector constructors join arguments from left to right. Missing components become zero; excess components are rejected. Float constructors can convert matching integer dimensions; int constructors accept integers only."),
                    tr("用 <code>.xyzw</code> 或 <code>.rgba</code> 选择最多 4 个分量；两套名称不可混用。", "Select up to 4 components with <code>.xyzw</code> or <code>.rgba</code>. Do not mix the two naming sets.")) + code("float4 color = float4(0.2, 0.4, 0.8, 1.0);\nfloat3 rgb = color.rgb;\nreturn float4(rgb, 1.0);"))
                + section(tr("运算与条件", "Operators and conditions"), bullets(
                    tr("算术运算：<code>+ - * / %</code>；<code>floatN * float</code> 及反向写法表示标量乘向量。", "Arithmetic: <code>+ - * / %</code>. <code>floatN * float</code> and the reverse order multiply a vector by a scalar."),
                    tr("比较返回 bool；<code>&amp;&amp;</code>、<code>||</code>、<code>!</code> 只接受 bool。", "Comparisons return bool. <code>&amp;&amp;</code>, <code>||</code>, and <code>!</code> require bool values."),
                    tr("用三元表达式 <code>条件 ? 值A : 值B</code> 选择结果。", "Use <code>condition ? valueA : valueB</code> to choose a result.")))
                + section(tr("命名变量与控制流", "Named variables and control flow"), bullets(
                    tr('<code>set(value, "name")</code> 写入并返回命名变量的值。', '<code>set(value, "name")</code> stores and returns a named value.'),
                    tr('<code>isdefined("name")</code> 检查变量是否存在。', '<code>isdefined("name")</code> checks whether a variable exists.'),
                    tr("<code>sequence(first, last)</code> 先计算 first，再计算并返回 last。", "<code>sequence(first, last)</code> evaluates first, then evaluates and returns last."),
                    tr("<code>while(init, exit_condition, loop_body, max_iterations)</code> 先执行 init，再循环检查退出条件、计算循环体。init 与 loop_body 类型须一致，退出条件为 bool。", "<code>while(init, exit_condition, loop_body, max_iterations)</code> runs init, then checks the exit condition and evaluates the body repeatedly. Init and loop_body must share a type; the exit condition is bool.")) + code('float initialized = set(0.0, "counter");\nbool done = get_float("counter") >= 4.0;\nfloat next = set(get_float("counter") + 1.0, "counter");\nreturn while(initialized, done, next, 32);'))
                + section(tr("矩阵", "Matrices"), paragraph(tr("矩阵构造器需要恰好 N×N 个 float 标量，按行排列。只支持矩阵乘同宽度 float 向量；不支持矩阵乘矩阵或运行时矩阵输入。", "Matrix constructors take exactly N×N float scalars in row order. Multiply only by a float vector of the same width; matrix-matrix multiplication and runtime matrix inputs are unsupported.")) + code("float3x3 basis = float3x3(\n    1.0, 0.0, 0.0,\n    0.0, 1.0, 0.0,\n    0.0, 0.0, 1.0\n);\nreturn basis * float3(1.0, 2.0, 3.0);"))
                + section(tr("采样端口与可调参数注释", "Sample inputs and adjustable parameters"), paragraph(tr("Agent / MCP 生成采样代码时，需要在开头列出每个槽位的图像、用途及假设。按这些说明连接图像；注释本身不代表已连接。", "Agent / MCP sampling code must list each input image, purpose, and assumptions at the top. Connect images accordingly; the comments do not verify connections.")) + code('// Agent texture slots: 0=base color\n// Input 0: connect=base color image; purpose=color sampling; notes=UV uses $pos.\n// Parameter strength: intensity; range 0.0-1.0; larger values brighten.\nfloat strength = 0.5;') + paragraph(tr("新增或修改可调参数时，在声明旁用 <code>// Parameter 名称: …</code> 说明用途、范围或单位及调节效果。中间计算量不需要标为可调参数。", "For new or changed settings, add a nearby <code>// Parameter name: …</code> comment with purpose, range or units, and effect. Intermediate values need no parameter label.")))
                + section(tr("使用限制", "Limits"), bullets(
                    tr("采样的 <code>input_index</code> 和 <code>filtering</code> 必须直接写整数字面量。", "Sampling <code>input_index</code> and <code>filtering</code> must be integer literals."),
                    tr("set / isdefined 的名称必须是非空字符串字面量。while 的迭代上限必须是整数字面量；<code>-1</code> 表示无上限。", "Names for set / isdefined must be non-empty string literals. The while iteration limit must be an integer literal; <code>-1</code> means no limit."),
                    tr("不支持语句级 if、通用赋值语句、数组、指针或自定义函数。用三元表达式和上述控制流函数表达相应逻辑。", "Statement-level if, general assignment statements, arrays, pointers, and user-defined functions are unsupported. Use ternary expressions and the control-flow functions above."))))
        if index == 3:
            query = query.casefold()
            functions = tuple(item for item in EDITOR_FUNCTIONS if not query or query in f"{item.name} {item.signature} {item.description_zh} {item.description_en} {item.example}".casefold())
            entries = "".join(section(f"<code>{item.name}</code>", f"<p class='signature'>{html.escape(item.signature)}</p>" + paragraph(html.escape(item.description_zh if zh else item.description_en)) + code(item.example)) for item in functions)
            if not functions:
                entries = paragraph(tr("没有匹配的函数，请尝试其他函数名或用途关键词。", "No matching functions. Try a different name or purpose."))
            return page(tr("支持的函数", "Editor-supported functions"), tr("搜索函数名或用途，查看调用方式与示例。以下示例是用法片段；其中引用的变量须先声明。完整程序见“示例库”。", "Search by name or purpose to see signatures and examples. These are usage snippets; declare referenced variables first. See Example library for complete programs."), entries)
        if index == 4:
            shortcuts = (
                ("Ctrl+Enter", tr("编译当前图", "Compile current graph")), ("Ctrl+S", tr("保存源码到图", "Save source in graph")),
                ("Ctrl+Shift+I", tr("格式化源码", "Format source")), ("Ctrl+F / Ctrl+H", tr("查找 / 替换", "Find / replace")),
                ("Ctrl+G", tr("跳转行", "Go to line")), ("F2", tr("重命名变量", "Rename symbol")),
                ("F8 / Shift+F8", tr("下一个 / 上一个诊断", "Next / previous diagnostic")),
                ("Ctrl+Shift+O", tr("显示变量列表", "Show symbols")), ("Ctrl+Shift+Enter", tr("发送 Agent 请求", "Send Agent request")),
                ("Ctrl++ / Ctrl+- / Ctrl+0", tr("放大 / 缩小 / 重置代码字号", "Increase / decrease / reset code font size")))
            return page(tr("快捷功能", "Shortcuts"), tr("编辑代码时可使用以下快捷键。", "Use these shortcuts while editing code."), table((tr("快捷键", "Shortcut"), tr("操作", "Action")), ((f"<code>{key}</code>", action) for key, action in shortcuts)))
        if index == 6:
            return page(tr("MCP 与多函数图", "MCP and multiple function graphs"), tr("先选定要修改的图，再连接客户端、描述任务并检查结果。", "Choose the target graph, connect your client, describe the task, and check the result."),
                section(tr("1. 打开目标图", "1. Open the target graph"), paragraph(tr("在目标函数图的工具栏点击 DSL。在另一张图中再次点击 DSL，会添加一个标签；切换标签时，各图的草稿分别保留。请在关闭窗口或工程前保存需要的源码。", "Click DSL in the target function graph. Clicking DSL in another graph adds a tab; each tab retains its own draft. Save any source you need before closing the window or package.")))
                + section(tr("2. 连接 MCP 客户端", "2. Connect your MCP client"), bullets(
                    tr("打开 <b>更多 → MCP 配置</b>，复制连接配置，或复制 Agent 提示词发送给所用的 Agent。", "Open <b>More → MCP Configuration</b>. Copy the connection config, or send the copied Agent prompt to your Agent."),
                    tr("客户端需支持 <b>Streamable HTTP</b>。地址和 Bearer 令牌以配置窗口中显示的值为准。", "The client must support <b>Streamable HTTP</b>. Use the URL and Bearer token shown in the configuration dialog."),
                    tr("Agent 可先读取所选函数图所属 Substance Graph 的参数，再创建 Graph Parameters，设置 Identifier、类型、默认值、Min、Max、Clamp、Step、Visible If、Label 和 Group。创建前核对目标图；已有 Identifier 不覆盖，创建后请自行保存工程。", "The Agent can read and create Graph Parameters in the selected function graph's owning Substance graph, including Identifier, type, default value, Min, Max, Clamp, Step, Visible If, Label and Group. Confirm the target first; existing identifiers are not overwritten. Save the package after creation."),
                    tr("保持 Designer 运行。重启后若连接失败，请重新复制连接信息。令牌只提供给信任的本机客户端。", "Keep Designer running. If a connection fails after restarting, copy the details again. Share the token only with trusted local clients.")))
                + section(tr("3. 说明目标与任务", "3. Describe the target and task"), paragraph(tr("让 Agent 列出函数图，并用图名和标签短码确认目标，再说明想要的效果、输出类型与已连接的图像。多图同时打开时，不要只说“当前图”。", "Ask the Agent to list graphs and confirm the target by name and tab code. Then describe the result, output type, and connected images. With several graphs open, avoid an ambiguous “current graph”.")))
                + section(tr("4. 查看结果", "4. Review the result"), bullets(
                    tr("检查编译诊断，并在 Designer 中确认实际节点和效果。编译成功不等于纹理外观正确。", "Check diagnostics, then inspect the nodes and result in Designer. Successful compilation does not establish that the texture looks correct."),
                    tr("Pixel processor 可按需让外部 Agent 获取纹理预览；其他宿主暂不支持。使用采样时，请先确认对应图像输入实际连接。", "For Pixel processor, an external Agent can request a texture preview. Other hosts do not support this yet. Verify image connections first when sampling.")))
                + section(tr("多图与冲突处理", "Multiple graphs and conflicts"), bullets(
                    tr("内置 Agent 操作发送请求时选中的 DSL 标签。等待任务完成或停止后，再切换标签。", "The built-in Agent uses the DSL tab selected when you send a request. Wait for completion or stop before switching tabs."),
                    tr("提示源码冲突时，先让 Agent 重新读取源码再继续；同图正在编译时，等待任务结束后再提交。", "On a source conflict, ask the Agent to read the source again. If the graph is busy compiling, wait before submitting again."),
                    tr("宿主节点被删除或工程已关闭时，该标签会失效。此时仍可手动复制草稿，但无法保存到图或编译。", "Deleting the host or closing the package makes the tab unavailable. You can still copy its draft manually, but cannot save it to the graph or compile."))))
        title = EXAMPLE_TITLES.get(example_name, (example_name, example_name))[0 if zh else 1]
        return page(tr("示例库", "Example library"), tr("在下方选择示例。可复制代码；“加载到编辑器”会替换当前编辑区内容。", "Choose an example below. Copy the code, or use “Load into editor” to replace the current editor contents."), section(html.escape(title), code(HELP_EXAMPLES.get(example_name, ""))))

    def _restore_geometry(self) -> None:
        settings = QSettings()
        settings.beginGroup(_SETTINGS_GROUP)
        geometry = settings.value(_GEOMETRY_KEY)
        splitter_state = settings.value(_AGENT_SPLITTER_KEY)
        symbols_state = settings.value(_SYMBOLS_SPLITTER_KEY)
        settings.endGroup()
        if geometry:
            self.restoreGeometry(geometry)
        if splitter_state:
            self._editor_agent_splitter.restoreState(splitter_state)
        if symbols_state:
            self._workspace_splitter.restoreState(symbols_state)
        # Saved Qt splitter states also contain handle widths from older UIs.
        # Keep restored panel sizes, but use the current thin divider styling.
        self._editor_agent_splitter.setHandleWidth(1)
        self._workspace_splitter.setHandleWidth(1)

    def _restore_source(self) -> None:
        try:
            state = self._api.load_graph_state(self._graph)
        except DESIGNER_ERRORS as error:
            self._status.set_message("source_restore_failed", error=str(error))
            return
        source = state.get("source")
        self._last_successful_source = state.get("last_successful_source")
        graph_ir = state.get("last_graph_ir")
        self._last_graph_ir = graph_ir if isinstance(graph_ir, dict) else None
        agent_session = state.get("agent_session")
        if isinstance(agent_session, list):
            for message in agent_session:
                if not isinstance(message, dict):
                    continue
                role = message.get("role")
                content = message.get("content")
                style = message.get("style")
                if isinstance(role, str) and isinstance(content, str) and isinstance(style, str):
                    self._append_agent_card(role, content, style, persist=False)
                    self._agent_session_cards.append({"role": role, "content": content, "style": style})
        agent_history = state.get("agent_history")
        if isinstance(agent_history, list):
            self._agent_history = [
                {"role": message["role"], "content": message["content"]}
                for message in agent_history
                if isinstance(message, dict)
                and message.get("role") in ("user", "assistant")
                and isinstance(message.get("content"), str)
            ][-_AGENT_HISTORY_LIMIT:]
        try:
            self._node_map = dict(self._api.load_graph_node_map(self._graph) or {})
        except DESIGNER_ERRORS:
            self._node_map = {}
        if source is not None:
            self._editor.setPlainText(source)
        self._status.set_message('restored')
        if self._last_graph_ir:
            self._append_log(f"Restored last successful Graph IR ({len(self._last_graph_ir.get('nodes', ())) } nodes).")
        self._editor.document().setModified(False)

    def _save_source(self, show_error: bool = True) -> bool:
        if not self._check_target_health():
            if show_error:
                self._status.setText("目标图已失效，草稿仍保留，可从更多菜单导出。")
            return False
        try:
            self._api.save_graph_source(
                self._graph,
                self._editor.toPlainText(),
                last_successful_source=self._last_successful_source,
                graph_ir=self._last_graph_ir,
                agent_session=self._agent_session_for_storage(),
                agent_history=self._agent_history,
            )
        except DESIGNER_ERRORS as error:
            if show_error:
                self._status.set_message("source_save_failed", error=str(error))
            return False
        self._editor.document().setModified(False)
        self._set_source_dirty(False)
        if show_error:
            self._status.set_message('saved')
        return True

    def _on_source_modified(self, modified: bool) -> None:
        self._set_source_dirty(modified)

    def _set_source_dirty(self, dirty: bool) -> None:
        self._source_dirty = dirty
        suffix = " *" if dirty else ""
        self.setWindowTitle(f"{TRANSLATIONS[self._language]['window_title']}{suffix}")
        if hasattr(self, "_source_state"):
            self._source_state.setText(TRANSLATIONS[self._language]["source_modified" if dirty else "source_saved"])

    def _focus_find(self) -> None:
        self._show_find_bar()
        self._find_input.setFocus()
        self._find_input.selectAll()

    def _focus_replace(self) -> None:
        self._show_find_bar()
        self._replace_input.setFocus()
        self._replace_input.selectAll()

    def _show_find_bar(self) -> None:
        self._set_find_bar_visible(True)

    def _hide_find_bar(self) -> None:
        self._find_bar.setVisible(False)
        self._editor.setFocus()

    def _set_find_bar_visible(self, visible: bool) -> None:
        self._find_bar.setVisible(visible)

    def _update_cursor_status(self) -> None:
        cursor = self._editor.textCursor()
        self._cursor_status.setText(
            TRANSLATIONS[self._language]["line_column"].format(
                line=cursor.blockNumber() + 1,
                column=cursor.positionInBlock() + 1,
            )
        )

    def _sync_selected_node_source(self) -> None:
        """Follow a selected generated node back to its stored DSL location."""
        location = None
        for node in self._api.selected_graph_nodes():
            location = self._api.source_location_for_node(node, self._node_map)
            if location is not None:
                break
        if location is None:
            self._selected_node_location = None
            return
        key = (location["line"], location["column"])
        if key == self._selected_node_location:
            return
        self._selected_node_location = key
        self._editor.go_to_diagnostic(location)
        self._status.set_message("selected_node", line=key[0], column=key[1])

    def _goto_line(self) -> None:
        line, accepted = QInputDialog.getInt(
            self,
            TRANSLATIONS[self._language]["go_to_line"],
            TRANSLATIONS[self._language]["line"],
            self._editor.textCursor().blockNumber() + 1,
            1,
            max(1, self._editor.blockCount()),
        )
        if accepted:
            self._editor.go_to_diagnostic({"line": line, "column": 1})

    def _rename_symbol(self) -> None:
        cursor = self._editor.textCursor()
        probe = QTextCursor(cursor)
        probe.select(QTextCursor.SelectionType.WordUnderCursor)
        old_name = probe.selectedText()
        if not old_name or not old_name[0].isalpha() and old_name[0] != "_":
            self._status.set_message('rename_cursor')
            return
        new_name, accepted = QInputDialog.getText(
            self,
            TRANSLATIONS[self._language]["rename_title"],
            TRANSLATIONS[self._language]["new_name"],
            text=old_name,
        )
        if not accepted:
            return
        count = self._editor.rename_identifier(old_name, new_name)
        if count:
            self._status.set_message("renamed", count=count, name=old_name)
            self._append_log(f"Renamed '{old_name}' to '{new_name}' ({count} occurrence(s)).")
        else:
            self._status.set_message('rename_invalid')

    def _jump_diagnostic(self, direction: int) -> None:
        if not self._diagnostics:
            self._status.set_message('no_diagnostics')
            return
        self._diagnostic_index = (self._diagnostic_index + direction) % len(self._diagnostics)
        diagnostic = self._diagnostics[self._diagnostic_index]
        self._editor.go_to_diagnostic(diagnostic)
        self._show_diagnostic_status(diagnostic, include_index=True)

    def _set_log_visible(self, visible: bool) -> None:
        self._log_container.setVisible(visible)

    def _set_agent_visible(self, visible: bool) -> None:
        self._agent_panel.setVisible(visible)
        if self._agent_toolbar_button is not None:
            self._agent_toolbar_button.blockSignals(True)
            self._agent_toolbar_button.setChecked(visible)
            self._agent_toolbar_button.blockSignals(False)
        if visible:
            self._fit_side_panels()

    def _show_agent_settings(self) -> None:
        _AgentSettingsDialog(self, self._language).exec()
        self._refresh_agent_header()

    def _refresh_agent_header(self, *, reset_status: bool = True) -> None:
        try:
            _base_url, model, _api_key, reasoning_effort = AgentSettings.load()
        except AgentError:
            model, reasoning_effort = "", "medium"
        index = self._agent_reasoning_effort.findData(reasoning_effort)
        if index >= 0:
            self._agent_reasoning_effort.setCurrentIndex(index)
        text = TRANSLATIONS[self._language]
        self._agent_model_label.setText(model or text["agent_model_unconfigured"])
        if reset_status or not self._agent_status.text():
            self._agent_status.set_message("agent_ready")

    def _save_agent_reasoning_effort(self) -> None:
        AgentSettings.save_reasoning_effort(str(self._agent_reasoning_effort.currentData()))

    def _refresh_agent_reasoning_label(self) -> None:
        if self._agent_reasoning_card is None:
            return
        title = self._agent_reasoning_card.findChild(QToolButton, "agentReasoningToggle")
        if title is None:
            return
        lines = len(self._agent_reasoning.splitlines())
        title.setText(
            f"{TRANSLATIONS[self._language]['agent_reasoning']} ({lines})"
            if self._agent_worker is not None
            else TRANSLATIONS[self._language]["agent_reasoning_complete"].format(lines=lines)
        )

    def _refresh_agent_empty_state(self) -> None:
        if not hasattr(self, "_agent_empty_state"):
            return
        self._agent_empty_state.setVisible(
            not self._agent_messages_container.findChildren(QWidget, "agentMessageCard")
            and self._agent_reasoning_card is None
        )

    def _refresh_agent_send_state(self) -> None:
        self._agent_send_button.setEnabled(
            self._agent_worker is None
            and not self._agent_tool_pending
            and self._graph_health.get(self._active_graph_key, {}).get("available") is not False
            and bool(self._agent_input.toPlainText().strip())
        )
        self._refresh_agent_token_estimate()

    def _refresh_agent_token_estimate(self) -> None:
        prompt = self._agent_input.toPlainText().strip()
        self._agent_token_label.setVisible(bool(prompt))
        if not prompt:
            self._agent_token_label.clear()
            return
        messages = self._agent_messages_for(prompt)
        characters = sum(len(message["content"]) for message in messages)
        self._agent_token_label.setText(
            TRANSLATIONS[self._language]["agent_tokens"].format(count=max(1, (characters + 3) // 4))
        )

    def _agent_change_summary(self, before: str, after: str) -> str:
        added = max(0, len(after.splitlines()) - len(before.splitlines()))
        removed = max(0, len(before.splitlines()) - len(after.splitlines()))
        return_type = "unknown"
        for line in reversed(after.splitlines()):
            if line.strip().startswith("return "):
                return_type = line.strip()[7:].rstrip(";")
                break
        slots = texture_sample_slots(after) - texture_sample_slots(before)
        return TRANSLATIONS[self._language]["agent_changes"].format(
            added=added,
            removed=removed,
            return_type=return_type,
            slots=", ".join(str(slot) for slot in sorted(slots)) or TRANSLATIONS[self._language]["none"],
        )

    def _refresh_agent_result_card(self) -> None:
        before_after = self._agent_diff
        visible = before_after is not None or bool(self._agent_repair_prompt)
        self._agent_result_card.setVisible(visible)
        if not visible:
            return
        self._place_agent_result_card()
        text = TRANSLATIONS[self._language]
        stale = (
            self._agent_candidate_base_source is not None
            and self._agent_candidate_base_source != self._editor.toPlainText()
            and self._agent_result_state == "validated"
        )
        if stale:
            title, detail = text["agent_result_stale"], text["agent_result_stale_detail"]
        elif self._agent_result_state == "compiled":
            title, detail = text["agent_result"], text["agent_result_compiled"].format(
                nodes=self._last_compile_node_count or 0
            )
        elif self._agent_result_state == "applied":
            title, detail = text["agent_result"], text["agent_result_applied"]
        elif self._agent_result_state == "validated" and before_after is not None:
            title, detail = text["agent_result"], text["agent_result_valid"] + "\n" + self._agent_change_summary(*before_after)
        else:
            title, detail = text["agent_result"], text["agent_candidate_invalid"]
        self._agent_result_title.setText(title)
        self._agent_result_detail.setText(detail)
        self._agent_apply_button.setVisible(self._agent_candidate_source is not None and not stale)
        self._agent_compile_button.setVisible(self._agent_result_state == "applied")
        self._agent_undo_button.setVisible(self._agent_result_state == "applied")
        self._agent_diff_button.setVisible(before_after is not None)
        self._agent_copy_repair_button.setVisible(bool(self._agent_repair_prompt))

    def _place_agent_result_card(self) -> None:
        self._agent_messages_layout.removeWidget(self._agent_result_card)
        index = self._agent_messages_layout.indexOf(self._agent_last_response_card)
        self._agent_messages_layout.insertWidget(
            index + 1 if index >= 0 else self._agent_messages_layout.count() - 1,
            self._agent_result_card,
        )

    def _new_agent_chat(self) -> None:
        if self._agent_worker is not None:
            return
        if self._agent_history or self._agent_candidate_source or self._agent_input.toPlainText().strip():
            answer = QMessageBox.question(
                self,
                TRANSLATIONS[self._language]["agent_new_chat_title"],
                TRANSLATIONS[self._language]["agent_new_chat_message"],
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                QMessageBox.StandardButton.Cancel,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._agent_history.clear()
        self._agent_session_cards.clear()
        self._agent_reasoning = ""
        self._clear_agent_cards()
        self._agent_diff = None
        self._agent_candidate_source = None
        self._agent_candidate_base_source = None
        self._agent_result_state = ""
        self._agent_repair_prompt = ""
        self._refresh_agent_reasoning_label()
        self._refresh_agent_send_state()
        self._refresh_agent_result_card()
        self._refresh_agent_empty_state()
        self._save_source(show_error=False)

    def _show_agent_diff(self) -> None:
        if self._agent_diff is None:
            self._agent_status.set_message('agent_no_diff')
            return
        before, after = self._agent_diff
        slots = ", ".join(str(slot) for slot in sorted(texture_sample_slots(after))) or "none"
        metadata = f"DSL validation: passed | Assumed texture slots: {slots} | Designer lowering: not run"
        _AgentDiffDialog(self, self._language, before, after, metadata).exec()

    def _record_agent_event(self, event: str) -> None:
        self._agent_events.append(event)
        del self._agent_events[:-_AGENT_EVENT_LOG_LIMIT]
        self._append_log(f"Agent: {event}")

    def _copy_agent_repair_prompt(self) -> None:
        if not self._agent_repair_prompt:
            return
        QApplication.clipboard().setText(self._agent_repair_prompt)
        self._agent_status.set_message('agent_repair_copied')

    def _apply_agent_candidate(self) -> None:
        if self._agent_candidate_source is None:
            return
        if self._agent_candidate_base_source != self._editor.toPlainText():
            self._refresh_agent_result_card()
            return
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(self._agent_candidate_source + "\n")
        cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self._agent_candidate_source = None
        self._agent_result_state = "applied"
        self._agent_applied_source = self._editor.toPlainText()
        self._agent_status.set_message('agent_updated')
        self._record_agent_event("validated candidate applied manually")
        self._refresh_agent_result_card()

    def _undo_agent_result(self) -> None:
        if self._agent_diff is None or self._editor.toPlainText() != self._agent_applied_source:
            self._refresh_agent_result_card()
            return
        # setPlainText during tab restoration clears Qt's undo stack. Restore
        # this tab's recorded base source instead of undoing an unrelated edit.
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(self._agent_diff[0])
        cursor.endEditBlock()
        self._agent_result_state = "validated"
        self._agent_candidate_source = self._agent_diff[1] if self._agent_diff is not None else None
        self._agent_candidate_base_source = self._editor.toPlainText()
        self._refresh_agent_result_card()

    def _append_agent_card(self, role: str, content: str, style: str, *, persist: bool = True) -> QWidget:
        scrollbar = self._agent_messages_view.verticalScrollBar()
        at_bottom = scrollbar.value() >= scrollbar.maximum() - 4
        row = QWidget()
        row.setObjectName("agentMessageRow")
        row_layout = QHBoxLayout(row)
        row_layout.setContentsMargins(0, 0, 0, 0)
        card = QWidget()
        card.setObjectName("agentMessageCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(11, 9, 11, 9)
        card_layout.setSpacing(6)
        title = TranslatedLabel(TRANSLATIONS, self._language)
        role_key = {"You": "role_you", "Agent": "agent", "Agent validation": "role_validation", "Agent error": "role_error", "Source": "role_source"}.get(role)
        if role_key:
            title.set_message(role_key)
        else:
            title.setText(role)
        title.setObjectName("agentMessageRole")
        card_layout.addWidget(title)
        text, code = self._split_agent_code_block(content)
        body = None
        if text:
            text_body = QLabel(text)
            text_body.setTextFormat(Qt.TextFormat.PlainText)
            text_body.setObjectName("agentMessageBody")
            text_body.setWordWrap(True)
            text_body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            card_layout.addWidget(text_body)
            body = text_body
        if code:
            code_view = DslCodeEditor()
            code_view.setObjectName("agentDslCode")
            code_view.setPlainText(code)
            code_view.setReadOnly(True)
            code_view.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            code_view.setFont(code_font())
            # Keep long lines scrollable while always reserving every logical DSL line.
            code_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
            code_height = code_view.document().blockCount() * code_view.fontMetrics().lineSpacing()
            scrollbar_height = code_view.horizontalScrollBar().sizeHint().height()
            code_view.setFixedHeight(code_height + scrollbar_height + code_view.frameWidth() * 2 + 16)
            card_layout.addWidget(code_view)
            code_view.setProperty("fitContent", True)
            code_view.fit_content_height()
        if not text and not code:
            text_body = QLabel(content)
            text_body.setTextFormat(Qt.TextFormat.PlainText)
            text_body.setWordWrap(True)
            card_layout.addWidget(text_body)
            body = text_body
        card._agent_body = body
        card.setProperty("messageStyle", style)
        # Only localize application-generated notices, never user/model prose.
        card._system_content = text if role in ("Agent validation", "Source") or (role == "Agent" and not persist) else None
        self._translate_agent_notice(card)
        if style == "user":
            row_layout.addSpacing(20)
            row_layout.addWidget(card, stretch=4)
        else:
            row_layout.addWidget(card, stretch=4)
        self._agent_messages_layout.insertWidget(self._agent_messages_layout.count() - 1, row)
        self._refresh_agent_empty_state()
        if at_bottom:
            self._scroll_agent_messages_to_bottom()
        else:
            self._agent_new_messages_button.setVisible(True)
        if persist:
            self._agent_session_cards.append({"role": role, "content": content, "style": style})
            del self._agent_session_cards[:-_AGENT_SESSION_LIMIT]
            self._save_source(show_error=False)
        return row

    def _translate_agent_notice(self, card: QWidget) -> None:
        content = getattr(card, "_system_content", None)
        body = getattr(card, "_agent_body", None)
        if content is None or body is None:
            return
        keys = ("agent_generating_card", "agent_no_source", "agent_candidate_same", "agent_assumptions_missing", "agent_retrying", "agent_candidate_invalid", "agent_candidate_valid")
        for key in keys:
            for source in TRANSLATIONS.values():
                prefix = source[key]
                if content == prefix or content.startswith(prefix + "\n"):
                    suffix = content[len(prefix):]
                    if suffix.startswith("\nMissing slots: "):
                        suffix = "\n" + TRANSLATIONS[self._language]["missing_slots"].format(slots=suffix.removeprefix("\nMissing slots: "))
                    body.setText(TRANSLATIONS[self._language][key] + suffix)
                    return

    def _refresh_agent_card_language(self) -> None:
        for card in self._agent_messages_container.findChildren(QWidget, "agentMessageCard"):
            self._translate_agent_notice(card)

    def _agent_session_for_storage(self) -> list[dict[str, str]]:
        session: list[dict[str, str]] = []
        used = 0
        for message in reversed(self._agent_session_cards):
            size = len(message["role"]) + len(message["content"]) + len(message["style"])
            if used + size > _MAX_AGENT_SESSION_CHARS:
                continue
            session.append(message)
            used += size
        return list(reversed(session))


    @staticmethod
    def _split_agent_code_block(content: str) -> tuple[str, str]:
        match = re.search(r"```dsl\s*\n(.*?)\n```", content, flags=re.DOTALL | re.IGNORECASE)
        if match is None:
            return content, ""
        text = (content[:match.start()] + content[match.end():]).strip()
        return text, match.group(1).strip()

    def _clear_agent_cards(self) -> None:
        for index in range(self._agent_messages_layout.count() - 1, -1, -1):
            item = self._agent_messages_layout.itemAt(index)
            widget = item.widget()
            if widget is not None and widget not in (self._agent_result_card, self._agent_empty_state):
                self._agent_messages_layout.takeAt(index)
                widget.deleteLater()
        self._agent_messages_layout.removeWidget(self._agent_result_card)
        self._agent_messages_layout.insertWidget(1, self._agent_result_card)
        self._agent_pending_card = None
        self._agent_last_response_card = None
        self._agent_reasoning_card = None
        self._agent_reasoning_card_view = None
        self._refresh_agent_empty_state()

    def _scroll_agent_messages_to_bottom(self) -> None:
        scrollbar = self._agent_messages_view.verticalScrollBar()
        self._agent_programmatic_scroll = True
        scrollbar.setValue(scrollbar.maximum())
        self._agent_programmatic_scroll = False
        self._agent_follow_latest = True
        self._agent_new_messages_button.setVisible(False)

    def _stop_following_agent_messages(self) -> None:
        self._agent_follow_latest = False

    def _update_agent_follow_state(self, value: int) -> None:
        if self._agent_programmatic_scroll:
            return
        scrollbar = self._agent_messages_view.verticalScrollBar()
        self._agent_follow_latest = value >= scrollbar.maximum() - 4
        if self._agent_follow_latest:
            self._agent_new_messages_button.setVisible(False)

    def _discard_agent_pending_card(self) -> None:
        if self._agent_pending_card is not None:
            self._agent_messages_layout.removeWidget(self._agent_pending_card)
            self._agent_pending_card.deleteLater()
            self._agent_pending_card = None

    def _replace_agent_pending_card(self, role: str, content: str, style: str) -> None:
        self._discard_agent_pending_card()
        self._agent_last_response_card = self._append_agent_card(role, content, style)

    def _show_agent_reasoning_card(self) -> None:
        if self._agent_reasoning_card is not None:
            return
        card = QWidget()
        card.setObjectName("agentReasoningCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(11, 8, 11, 8)
        toggle = QToolButton()
        toggle.setObjectName("agentReasoningToggle")
        toggle.setCheckable(True)
        view = QLabel()
        view.setObjectName("agentReasoning")
        view.setWordWrap(True)
        view.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        view.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        toggle.toggled.connect(view.setVisible)
        toggle.setChecked(False)
        view.setVisible(False)
        layout.addWidget(toggle)
        layout.addWidget(view)
        response_index = self._agent_messages_layout.indexOf(self._agent_pending_card)
        self._agent_messages_layout.insertWidget(
            response_index if response_index >= 0 else self._agent_messages_layout.count() - 1,
            card,
        )
        self._agent_reasoning_card = card
        self._agent_reasoning_card_view = view
        self._refresh_agent_reasoning_label()

    def _finish_agent_reasoning_card(self) -> None:
        self._flush_agent_reasoning()
        if self._agent_reasoning_card is None:
            return
        toggle = self._agent_reasoning_card.findChild(QToolButton, "agentReasoningToggle")
        if toggle is not None:
            toggle.setChecked(False)
        self._refresh_agent_reasoning_label()

    def _agent_contract(self) -> str:
        metadata = language_metadata() or {}
        types = ", ".join(metadata.get("types", ()))
        signatures = metadata.get("builtin_signatures", ())
        builtin_details = "; ".join(
            f"{item.get('signature')} -> {item.get('return_type')}"
            for item in signatures
            if isinstance(item, dict) and isinstance(item.get("signature"), str)
        )
        builtins = builtin_details or ", ".join(metadata.get("builtins", ()))
        return f"Compiler metadata: types [{types}]. Built-ins [{builtins}]."

    @staticmethod
    def _bounded_text(text: str, limit: int) -> str:
        return text if len(text) <= limit else "[Earlier content omitted]\n" + text[-limit:]

    def _agent_history_for_request(self) -> list[dict[str, str]]:
        history: list[dict[str, str]] = []
        used = 0
        for message in reversed(self._agent_history[-_AGENT_HISTORY_LIMIT:]):
            content = message["content"]
            if used + len(content) > _MAX_AGENT_HISTORY_CHARS:
                continue
            history.append(message)
            used += len(content)
        return list(reversed(history))

    def _send_agent_message(self) -> None:
        message = self._agent_input.toPlainText().strip()
        if not message:
            return
        self._agent_input.clear()
        self._send_agent_request(message)

    def _agent_messages_for(self, prompt: str) -> list[dict[str, Any]]:
        """Build the only Agent context: current source and matching diagnostics."""
        diagnostics = self._bounded_text(
            json.dumps(self._diagnostics, ensure_ascii=False, indent=2),
            _MAX_AGENT_DIAGNOSTICS_CHARS,
        )
        output_types = self._output_probe_allowed
        sampling_available = bool(getattr(self, "_sampling_available", False))
        pos_available = bool(getattr(self, "_pos_probe_available", False))
        existing_slot_mapping = texture_slot_assumption_line(self._editor.toPlainText()) or "none"
        mcp_target = "MCP target unavailable"
        if self._mcp_controller is not None:
            try:
                record = self._mcp_controller.register_graph(self._graph)
                graph_context = self._mcp_controller.graph_context(record.graph_id)
                mcp_target = f"MCP graph_id: {record.graph_id}; expected_revision: {graph_context['revision']}"
            except BaseException as error:
                mcp_target = f"MCP target unavailable: {error}"
        capability_facts = (
            f"$pos input: {'available' if pos_available else 'unavailable'}. "
            f"Sampling nodes: {'available' if sampling_available else 'unavailable'}."
        )
        reasoning_rule = (
            "Do not emit reasoning, planning, or chain-of-thought. Return only a concise answer and the final code."
            if not self._agent_reasoning_effort.currentData()
            else "Keep any reasoning private and concise; do not repeat the prompt or source."
        )
        mode_rule = (
            "Explain mode: answer the user's question concisely. Do not emit a DSL code block and do not propose source changes."
            if self._agent_mode.currentData() == "explain"
            else "Edit mode: make the smallest correct source change."
        )
        compiler_limits = json.dumps((language_metadata() or {}).get("compiler_limits", {}))
        system = f"""You edit Substance Designer DSL, not HLSL. Return valid DSL only.

Compiler limits: {compiler_limits}
{COMPILER_LIMITS_RULE}

Graph Parameters: use dsl_get_graph_parameters to read the owning Substance graph, confirm its target, then dsl_create_graph_parameter with the returned parameters_revision. This creates parent graph parameters with identifier/type/default_value and optional min/max/clamp/step/visible_if/label/group. Existing identifiers are never overwritten. Read the parameter through a typed get_* call such as get_float("strength") in DSL and compile separately after creation. If tools are unavailable, explain that parameter creation requires the MCP tools; do not claim creation from a code block alone.

DSL contract: explicit declarations; exactly one return. {self._agent_contract()} Allowed constructors match vector/matrix types; use .xyzw/.rgba swizzles. Matrices require row-major float scalars and only multiply same-width float vectors.

Only call the built-ins listed in Compiler metadata and match their signatures exactly. The documented HLSL-style math helpers are available through this list. All other calls, including HLSL intrinsics, are invalid. Sampling returns [0, 1]; decode_snorm converts it to [-1, 1] once; saturate returns [0, 1]. Math helpers such as clamp, saturate, lerp, rsqrt, frac, sign, step, smoothstep, length, distance, normalize, cross, reflect, radians, degrees, rcp, and mad are compiler-expanded into arithmetic, comparisons, conditionals, dot products, swizzles, scalar multiplication, and vector constructors. Do not invent or request a functions.sbs composite node for them. Preserve their documented scalar/vector and dimension constraints; length and distance return float, cross requires float3, and normalize preserves the input vector type.

State and control-flow rules: set(value, "name") stores and returns a named context value, and isdefined("name") checks whether it exists; both names must be non-empty string literals. sequence(first, last) evaluates first before last and returns last. while(init, exit_condition, loop_body, max_iterations) requires a bool exit condition, matching init and loop-body types, and an integer-literal maximum; -1 disables the iteration limit. Use these built-ins instead of inventing assignment statements or statement-level loops.

Allowed expressions are constructors, swizzles, allowed calls, arithmetic, comparisons, bool logical operators, bool ternaries with compatible branches, and matrix-vector multiplication. Compatible dimensions are required except floatN * float and float * floatN. Convert int vectors with to_floatN before mixing with floats. Do not invent input names. {capability_facts}

Resource rule: the current source is an implementation to improve, not a complete inventory of host resources or an implementation boundary. Never declare a requested input, texture, vector, intermediate quantity, or composite operation unavailable merely because it is absent from current source. First search for an implementation using the graph's allowed resource channels, then decompose the operation into valid samples, constructors, swizzles, conversions, arithmetic, dot products, and intermediate declarations. When texture roles are unspecified, choose explicit literal sample indices. If Edit mode uses sample_gray or sample_color, the FIRST DSL line MUST map EVERY sampled slot as // Agent texture slots: 0=role, 1=role. Before any code, add one // Input N: connect=<required image>; purpose=<how the sample is used>; notes=<range, color space, or assumptions> line for EACH sampled slot. Preserve and update these comments when revising source. They are Agent assumptions and user instructions, not detected host connections. For each newly introduced or changed user-tunable constant or graph input, add a nearby // Parameter name: <purpose, useful range or units, effect of adjustment> comment. Do not label intermediate calculations as tunable. Only report a missing prerequisite if the operation requires a DSL capability absent from the contract after this decomposition; identify that missing capability precisely. Never substitute unchanged source for an unimplemented request.

Visual feedback rule: do not routinely read a function result image after compilation. Sampling-node availability and Agent texture-slot mappings do not prove that image inputs are connected; the current graph context does not verify individual image connections. When source uses sample_gray or sample_color, an unconnected or unknown host image input can make a preview misleading; do not judge visual quality from it unless the required connections are independently verified. When source is independent of sampled image inputs, an on-demand Pixel Processor preview may support visual iteration. This built-in Agent has no image-preview tool, so report compilation status and diagnostics without claiming to have seen or verified the rendered appearance.

Never output HLSL, Designer APIs, node code, or an hlsl fenced block. {mode_rule} {reasoning_rule} In Edit mode, use the DSL tools when they are available: read the contract and target context, validate complete source with dsl_validate_source, submit through dsl_submit_and_compile, then inspect the terminal job diagnostics before attempting a repair. Do not claim a graph was compiled unless a tool result reports succeeded. If tools are unavailable, end with exactly one complete fenced dsl code block containing the full revised source."""
        context = (
            f"Expected output: {', '.join(output_types) or 'none'}\n"
            f"$pos input: {'available' if pos_available else 'unavailable'}\n"
            f"Sampling nodes: {'available' if sampling_available else 'unavailable'}\n"
            f"Existing Agent texture-slot mapping: {existing_slot_mapping}\n"
            f"{mcp_target}\n"
            "The public Designer SDK does not expose this host's allowed output type set; only return one of the user-allowed types.\n\n"
            "Current DSL source:\n```dsl\n"
            f"{self._editor.toPlainText()}\n```\n\n"
            f"Current diagnostics:\n{diagnostics}\n\nUser request:\n{prompt}"
        )
        return [{"role": "system", "content": system}, *self._agent_history_for_request(), {"role": "user", "content": context}]

    def _agent_tool_definitions(self) -> list[dict[str, Any]]:
        if self._mcp_controller is None or self._agent_mode.currentData() == "explain":
            return []
        return [
            {"type": "function", "function": {"name": "dsl_get_contract", "description": "Read DSL creation rules and supported functions.", "parameters": {"type": "object", "properties": {"section": {"type": "string"}}}}},
            {"type": "function", "function": {"name": "dsl_get_graph_context", "description": "Read a target function graph source and revision.", "parameters": {"type": "object", "properties": {"graph_id": {"type": "string"}}, "required": ["graph_id"]}}},
            *[{"type": "function", "function": {"name": tool["name"], "description": tool["description"], "parameters": tool["inputSchema"]}}
              for tool in graph_parameter_tools()],
            {"type": "function", "function": {"name": "dsl_validate_source", "description": "Validate complete DSL source with the live compiler without changing the graph.", "parameters": {"type": "object", "properties": {"source": {"type": "string"}}, "required": ["source"]}}},
            {"type": "function", "function": {"name": "dsl_submit_and_compile", "description": "Submit complete DSL source and compile it for a revision-checked graph.", "parameters": {"type": "object", "properties": {"graph_id": {"type": "string"}, "source": {"type": "string"}, "expected_revision": {"type": "string"}, "request_id": {"type": "string"}}, "required": ["graph_id", "source", "expected_revision", "request_id"]}}},
            {"type": "function", "function": {"name": "dsl_get_job", "description": "Read terminal compile result and structured diagnostics.", "parameters": {"type": "object", "properties": {"job_id": {"type": "string"}}, "required": ["job_id"]}}},
        ]

    def _execute_agent_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if self._mcp_controller is None:
            return {"ok": False, "error": {"code": "tools_unavailable", "message": "The DSL MCP controller is unavailable."}}
        try:
            if self._agent_cancelled or self._agent_target_key != self._active_graph_key:
                return {"ok": False, "error": {"code": "agent_target_changed", "message": "Agent target changed or request cancelled."}}
            if name in {"dsl_get_graph_context", "dsl_submit_and_compile", "dsl_get_graph_parameters", "dsl_create_graph_parameter"}:
                if not self._agent_target_graph_id or arguments.get("graph_id") != self._agent_target_graph_id:
                    return {"ok": False, "error": {"code": "agent_target_mismatch", "message": "The built-in Agent may only access the tab where this request started."}}
            if name == "dsl_get_contract":
                return {"ok": True, "result": self._mcp_controller.contract(str(arguments.get("section", "all")))}
            if name == "dsl_get_graph_context":
                return {"ok": True, "result": self._mcp_controller.graph_context(str(arguments.get("graph_id", "")))}
            if name == "dsl_get_graph_parameters":
                return {"ok": True, "result": self._mcp_controller.graph_parameters(str(arguments.get("graph_id", "")))}
            if name == "dsl_create_graph_parameter":
                return {"ok": True, "result": self._mcp_controller.create_graph_parameter(**arguments)}
            if name == "dsl_validate_source":
                return {"ok": True, "result": self._mcp_controller.validate_source(str(arguments.get("source", "")))}
            if name == "dsl_submit_and_compile":
                if self._agent_source_snapshot != self._editor.toPlainText():
                    return {"ok": False, "error": {"code": "revision_conflict", "message": "Source changed after the Agent request. Start a new request."}}
                if self._agent_tool_submit_count >= 4:
                    return {"ok": False, "error": {"code": "repair_limit", "message": "The Agent may submit one initial version and at most three repairs."}}
                result = self._mcp_controller.submit(
                    graph_id=str(arguments.get("graph_id", "")),
                    source=str(arguments.get("source", "")),
                    expected_revision=str(arguments.get("expected_revision", "")),
                    request_id=str(arguments.get("request_id", "")),
                    origin="agent",
                )
                self._agent_tool_submit_count += 1
                return {"ok": True, "result": result}
            if name == "dsl_get_job":
                result = self._mcp_controller.job(str(arguments.get("job_id", "")))
                if result.get("graph_id") != self._agent_target_graph_id:
                    return {"ok": False, "error": {"code": "agent_target_mismatch", "message": "Job belongs to another graph."}}
                return {"ok": True, "result": result}
            return {"ok": False, "error": {"code": "unknown_tool", "message": f"Unsupported DSL tool {name}."}}
        except BaseException as error:
            return {"ok": False, "error": {"code": getattr(error, "code", "tool_error"), "message": str(error)}}

    def _continue_agent_with_tools(self) -> None:
        if self._agent_cancelled or self._agent_worker is not None or self._agent_target_key != self._active_graph_key:
            return
        try:
            base_url, model, api_key, _saved_effort = AgentSettings.load()
            client = AgentClient(base_url, model, api_key, str(self._agent_reasoning_effort.currentData()))
        except AgentError as error:
            self._agent_status.setText(str(error))
            return
        self._agent_request_id += 1
        self._agent_worker = _AgentWorker(self._agent_request_id, client, self._agent_tool_messages, self._agent_tool_definitions())
        self._agent_worker.chunk.connect(self._append_agent_chunk)
        self._agent_worker.completed.connect(self._finish_agent_request)
        self._agent_worker.finished.connect(self._agent_worker.deleteLater)
        self._agent_send_button.setVisible(False)
        self._agent_stop_button.setVisible(True)
        self._agent_stop_button.setEnabled(True)
        self._agent_worker.start()

    def _execute_agent_tool_calls(self, calls: list[dict[str, Any]], content: str) -> None:
        assistant_calls: list[dict[str, Any]] = []
        tool_messages: list[dict[str, Any]] = []
        submitted_jobs: list[tuple[dict[str, Any], str]] = []
        for index, call in enumerate(calls):
            function = call.get("function") if isinstance(call, dict) else None
            name = function.get("name") if isinstance(function, dict) else ""
            raw_arguments = function.get("arguments", "{}") if isinstance(function, dict) else "{}"
            try:
                arguments = json.loads(raw_arguments)
            except (TypeError, json.JSONDecodeError):
                arguments = {}
            if not isinstance(arguments, dict):
                arguments = {}
            call_id = str(call.get("id") or f"dsl_tool_{index}")
            normalized = {"id": call_id, "type": "function", "function": {"name": str(name), "arguments": json.dumps(arguments, ensure_ascii=False)}}
            result = self._execute_agent_tool(str(name), arguments)
            assistant_calls.append(normalized)
            tool_message = {"role": "tool", "tool_call_id": call_id, "content": json.dumps(result, ensure_ascii=False)}
            tool_messages.append(tool_message)
            job = result.get("result", {}).get("job") if isinstance(result.get("result"), dict) else None
            if str(name) == "dsl_submit_and_compile" and isinstance(job, dict) and isinstance(job.get("job_id"), str):
                submitted_jobs.append((tool_message, job["job_id"]))
        self._agent_tool_messages.append({"role": "assistant", "content": content or None, "tool_calls": assistant_calls})
        self._agent_tool_messages.extend(tool_messages)
        if submitted_jobs:
            self._agent_tool_pending = submitted_jobs
            self._agent_send_button.setVisible(False)
            self._agent_stop_button.setVisible(True)
            self._agent_stop_button.setEnabled(True)
            self._wait_for_agent_tool_jobs()
            return
        self._continue_agent_with_tools()

    def _wait_for_agent_tool_jobs(self, request_id: int | None = None) -> None:
        if request_id is not None and request_id != self._agent_request_id:
            return
        if self._agent_cancelled or self._mcp_controller is None or self._agent_target_key != self._active_graph_key:
            return
        active = False
        for message, job_id in self._agent_tool_pending:
            try:
                payload = self._mcp_controller.job(job_id)
            except BaseException as error:
                payload = {"job_id": job_id, "state": "failed", "diagnostics": [{"code": "tool_error", "message": str(error)}]}
            message["content"] = json.dumps({"ok": True, "result": payload}, ensure_ascii=False)
            active = active or payload.get("state") in {"queued", "compiling", "lowering"}
            self._agent_tool_job_succeeded = self._agent_tool_job_succeeded or payload.get("state") == "succeeded"
            if payload.get("state") == "succeeded":
                self._agent_source_snapshot = str(payload.get("source", self._agent_source_snapshot))
        if active:
            current_request = self._agent_request_id
            QTimer.singleShot(100, lambda: self._wait_for_agent_tool_jobs(current_request))
            return
        self._agent_tool_pending = []
        self._continue_agent_with_tools()

    def _send_agent_request(self, prompt: str, retry: bool = False) -> None:
        if not self._check_target_health():
            self._agent_status.setText("目标图已失效，请导出草稿或重新打开有效的函数图。")
            return
        if self._agent_worker is not None or self._agent_tool_pending:
            return
        # Keep diagnostics tied to exactly the source sent to the remote Agent.
        try:
            self._compile_source()
        except DESIGNER_ERRORS as error:
            self._agent_status.set_message("diagnostics_prepare_failed", error=str(error))
            return
        try:
            base_url, model, api_key, _saved_effort = AgentSettings.load()
            client = AgentClient(base_url, model, api_key, str(self._agent_reasoning_effort.currentData()))
        except AgentError as error:
            self._agent_status.setText(str(error))
            return
        self._agent_request_id += 1
        self._agent_cancelled = False
        self._agent_final_started = False
        self._agent_prompt = prompt
        if not retry:
            self._agent_target_key = self._active_graph_key
            self._agent_source_snapshot = self._editor.toPlainText()
            self._agent_target_graph_id = None
            if self._mcp_controller is not None:
                self._agent_target_graph_id = self._mcp_controller.register_graph(self._graph).graph_id
        if not retry:
            self._record_agent_event(
                f"request started; mode={self._agent_mode.currentData()}; "
                f"effort={self._agent_reasoning_effort.currentData() or 'none'}"
            )
        if not retry:
            self._agent_original_prompt = prompt
            self._agent_retry_count = 0
            self._agent_repair_prompt = ""
            self._agent_candidate_source = None
            self._agent_candidate_base_source = None
            self._agent_applied_source = None
            self._agent_result_state = ""
            self._agent_tool_messages = self._agent_messages_for(prompt)
            self._agent_tool_submit_count = 0
            self._agent_tool_job_succeeded = False
        else:
            self._agent_tool_messages = self._agent_messages_for(prompt)
            self._append_agent_card("You", prompt, "user")
            self._agent_pending_card = self._append_agent_card(
                "Agent",
                TRANSLATIONS[self._language]["agent_generating_card"],
                "agent",
                persist=False,
            )
            self._refresh_agent_result_card()
        self._agent_reasoning = ""
        self._agent_reasoning_render_timer.stop()
        self._agent_stream_content = ""
        self._refresh_agent_reasoning_label()
        messages = self._agent_tool_messages if self._agent_tool_messages else self._agent_messages_for(prompt)
        self._agent_worker = _AgentWorker(self._agent_request_id, client, messages, self._agent_tool_definitions())
        self._agent_worker.chunk.connect(self._append_agent_chunk)
        self._agent_worker.completed.connect(self._finish_agent_request)
        self._agent_worker.finished.connect(self._agent_worker.deleteLater)
        self._agent_status.set_message('agent_generating')
        self._agent_send_button.setVisible(False)
        self._agent_stop_button.setVisible(True)
        self._agent_stop_button.setEnabled(False)
        self._agent_stop_delay.start()
        self._refresh_agent_send_state()
        self._agent_worker.start()

    def _append_agent_chunk(self, request_id: int, kind: str, chunk: str) -> None:
        if (
            request_id == self._agent_request_id
            and not self._agent_cancelled
            and kind == "content"
            and self._agent_pending_card is not None
        ):
            self._agent_stream_content += chunk
            body = getattr(self._agent_pending_card, "_agent_body", None)
            if body is not None:
                body.setText(self._agent_stream_content)
            if self._agent_follow_latest:
                QTimer.singleShot(0, self._scroll_agent_messages_to_bottom)
            else:
                self._agent_new_messages_button.setVisible(True)
            return
        if (
            request_id == self._agent_request_id
            and not self._agent_cancelled
            and kind == "reasoning"
            and self._agent_reasoning_effort.currentData()
        ):
            self._agent_reasoning += chunk
            self._show_agent_reasoning_card()
            if not self._agent_reasoning_render_timer.isActive():
                self._agent_reasoning_render_timer.start()
            self._refresh_agent_reasoning_label()

    def _flush_agent_reasoning(self) -> None:
        if self._agent_reasoning_card_view is None:
            return
        self._agent_reasoning_card_view.setText(self._agent_reasoning)
        if self._agent_follow_latest:
            QTimer.singleShot(0, self._scroll_agent_messages_to_bottom)
        else:
            self._agent_new_messages_button.setVisible(True)

    def _cancel_agent_request(self) -> None:
        self._agent_cancelled = True
        if self._agent_worker is not None:
            self._agent_worker.cancel()
        if self._mcp_controller is not None:
            for _message, job_id in self._agent_tool_pending:
                self._mcp_controller.cancel_job(job_id)
        self._agent_tool_pending = []
        self._agent_status.set_message('agent_cancelled')
        if self._agent_worker is None:
            self._agent_send_button.setVisible(True)
            self._agent_stop_button.setVisible(False)
        self._refresh_agent_send_state()

    def _finish_agent_request(self, request_id: int, response: object) -> None:
        if request_id != self._agent_request_id:
            return  # Late completion must not clear another request's worker.
        worker = self._agent_worker
        self._agent_worker = None
        self._agent_stop_delay.stop()
        self._agent_send_button.setVisible(True)
        self._agent_stop_button.setVisible(False)
        if worker is not None and worker.isRunning():
            worker.wait()
        if self._agent_cancelled or request_id != self._agent_request_id:
            self._discard_agent_pending_card()
            self._finish_agent_reasoning_card()
            self._refresh_agent_send_state()
            return
        if isinstance(response, BaseException):
            self._discard_agent_pending_card()
            self._finish_agent_reasoning_card()
            self._record_agent_event("request failed")
            self._agent_status.setText(str(response))
            self._append_agent_card("Agent error", str(response), "error")
            self._refresh_agent_reasoning_label()
            self._refresh_agent_send_state()
            return
        tool_calls: list[dict[str, Any]] = []
        if isinstance(response, dict):
            content = response.get("content", "")
            final_response = content if isinstance(content, str) else ""
            raw_calls = response.get("tool_calls", ())
            tool_calls = raw_calls if isinstance(raw_calls, list) else []
        else:
            final_response = str(response)
        if tool_calls:
            if self._agent_pending_card is not None:
                body = getattr(self._agent_pending_card, "_agent_body", None)
                if body is not None:
                    body.setText("Agent is executing DSL tools…")
            self._finish_agent_reasoning_card()
            self._execute_agent_tool_calls(tool_calls, final_response)
            return
        if self._agent_target_key is not None and self._agent_target_key != self._active_graph_key:
            return
        self._replace_agent_pending_card("Agent", final_response, "agent")
        self._finish_agent_reasoning_card()
        self._refresh_agent_reasoning_label()
        if self._agent_mode.currentData() == "explain":
            self._agent_history.extend((
                {"role": "user", "content": self._agent_original_prompt},
                {"role": "assistant", "content": self._bounded_text(final_response, 2048)},
            ))
            self._agent_history = self._agent_history[-_AGENT_HISTORY_LIMIT:]
            self._agent_status.set_message('agent_ready')
            self._refresh_agent_send_state()
            return
        # A tool-directed edit has already been compiled and lowered by the
        # MCP controller.  The model's final turn is a user-facing summary,
        # not another source candidate to apply locally.
        if self._agent_tool_job_succeeded:
            self._agent_history.extend((
                {"role": "user", "content": self._agent_original_prompt},
                {"role": "assistant", "content": self._bounded_text(final_response, 2048)},
            ))
            self._agent_history = self._agent_history[-_AGENT_HISTORY_LIMIT:]
            self._record_agent_event("tool-directed compile succeeded")
            self._agent_status.set_message('agent_ready')
            self._refresh_agent_send_state()
            return
        source = extract_dsl_source(final_response)
        if source is None:
            self._append_agent_card("Agent validation", TRANSLATIONS[self._language]["agent_no_source"], "error")
            self._agent_status.set_message('agent_ready')
            self._refresh_agent_send_state()
            return
        before = self._editor.toPlainText()
        if self._agent_source_snapshot is not None and before != self._agent_source_snapshot:
            self._agent_status.setText("源码已在请求后改变，Agent 结果未应用。请重新发送请求。")
            self._refresh_agent_send_state()
            return
        if source.strip() == before.strip():
            self._agent_status.set_message('agent_candidate_same')
            self._append_agent_card("Source", TRANSLATIONS[self._language]["agent_candidate_same"], "agent")
            self._refresh_agent_send_state()
            return
        annotation_issues = sample_input_annotation_issues(source, texture_sample_slots(source))
        if annotation_issues:
            self._set_diagnostics(())
            self._agent_status.set_message('agent_assumptions_missing')
            self._append_agent_card(
                "Agent validation",
                TRANSLATIONS[self._language]["agent_assumptions_missing"]
                + "\n" + "\n".join(annotation_issues),
                "error",
            )
            self._record_agent_event("candidate rejected; texture slot assumptions missing")
            if self._agent_retry_count < 3:
                self._agent_retry_count += 1
                repair_prompt = (
                    f"Repair the candidate DSL for the original request: {self._agent_original_prompt}\n\n"
                    "Candidate DSL:\n```dsl\n"
                    f"{source}\n```\n\n"
                    "Validation error: " + " ".join(annotation_issues)
                    + " Return a corrected full DSL source with all sampled inputs documented before code."
                )
                self._agent_repair_prompt = repair_prompt
                self._agent_status.set_message('agent_retrying')
                self._record_agent_event(f"candidate rejected; repair attempt {self._agent_retry_count}/3 for slot assumptions")
                self._send_agent_request(repair_prompt, retry=True)
            self._refresh_agent_result_card()
            return
        candidate_response = compile_source(source, context={})
        if not candidate_response.success:
            self._set_diagnostics(candidate_response.diagnostics)
            if self._agent_retry_count < 3:
                self._agent_retry_count += 1
                repair_prompt = (
                    f"Repair the candidate DSL for the original request: {self._agent_original_prompt}\n\n"
                    "Candidate DSL:\n```dsl\n"
                    f"{source}\n```\n\n"
                    "Compiler diagnostics:\n"
                    + "\n".join(
                        f"[{diagnostic.get('code', '')}] {diagnostic.get('message', '')}"
                        for diagnostic in candidate_response.diagnostics
                    )
                    + "\n\nReturn a corrected full DSL source."
                )
                self._agent_repair_prompt = repair_prompt
                self._agent_status.set_message('agent_retrying')
                self._record_agent_event(f"candidate rejected; repair attempt {self._agent_retry_count}/3")
                self._append_agent_card(
                    "Agent validation",
                    TRANSLATIONS[self._language]["agent_retrying"],
                    "error",
                )
                self._send_agent_request(repair_prompt, retry=True)
                return
            self._agent_status.set_message('agent_candidate_invalid')
            self._record_agent_event("candidate rejected after repair")
            self._append_agent_card(
                "Agent validation",
                TRANSLATIONS[self._language]["agent_candidate_invalid"]
                + "\n"
                + "\n".join(
                    f"[{diagnostic.get('code', '')}] {diagnostic.get('message', '')}"
                    for diagnostic in candidate_response.diagnostics
                ),
                "error",
            )
            self._refresh_agent_result_card()
            self._refresh_agent_send_state()
            return
        self._agent_history.extend((
            {"role": "user", "content": self._agent_original_prompt},
            {"role": "assistant", "content": final_response},
        ))
        self._agent_history = self._agent_history[-_AGENT_HISTORY_LIMIT:]
        self._record_agent_event("candidate validated")
        self._append_agent_card(
            "Agent validation",
            TRANSLATIONS[self._language]["agent_candidate_valid"],
            "agent",
        )
        self._agent_diff = (before, source)
        self._agent_candidate_base_source = before
        self._agent_result_state = "validated"
        if not self._agent_auto_apply.isChecked():
            self._agent_candidate_source = source
            self._agent_status.set_message('agent_candidate_held')
            self._refresh_agent_result_card()
            self._refresh_agent_send_state()
            return
        cursor = self._editor.textCursor()
        cursor.beginEditBlock()
        cursor.select(QTextCursor.SelectionType.Document)
        cursor.insertText(source + "\n")
        cursor.endEditBlock()
        self._editor.setTextCursor(cursor)
        self._agent_result_state = "applied"
        self._agent_applied_source = self._editor.toPlainText()
        self._agent_status.set_message('agent_updated')
        self._refresh_agent_result_card()
        self._refresh_agent_send_state()

    def _toggle_diagnostics_panel(self, visible: bool) -> None:
        self._diagnostics_panel.setVisible(visible and bool(self._diagnostics))

    def _restore_last_successful_source(self) -> None:
        if self._last_successful_source is None:
            self._status.set_message('no_source')
            return
        answer = QMessageBox.question(
            self,
            TRANSLATIONS[self._language]["restore_title"],
            TRANSLATIONS[self._language]["restore_message"],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._editor.setPlainText(self._last_successful_source)
        self._status.set_message('restore_done')

    def _schedule_live_diagnostics(self) -> None:
        self._live_timer.start()

    def _run_live_diagnostics(self) -> None:
        if self._compile_worker is not None:
            return
        if self._live_diagnostic_worker is not None:
            self._live_timer.start()
            return
        source = self._editor.toPlainText()
        self._live_diagnostic_request_id += 1
        self._live_diagnostic_source = source
        self._live_diagnostic_worker = _CompileWorker(
            self._live_diagnostic_request_id,
            source,
        )
        self._live_diagnostic_worker.completed.connect(self._finish_live_diagnostics)
        self._live_diagnostic_worker.finished.connect(self._live_diagnostic_worker.deleteLater)
        self._live_diagnostic_worker.start()

    def _finish_live_diagnostics(self, request_id: int, response: object) -> None:
        self._live_diagnostic_worker = None
        if request_id != self._live_diagnostic_request_id:
            return
        if self._editor.toPlainText() != self._live_diagnostic_source:
            self._live_timer.start()
            return
        if isinstance(response, BaseException):
            return
        self._set_diagnostics(response.diagnostics)

    def _change_editor_zoom(self, delta: int) -> None:
        self._editor.zoomIn(delta)

    def _reset_editor_zoom(self) -> None:
        font = self._editor.font()
        font.setPointSizeF(code_font().pointSizeF())
        self._editor.setFont(font)

    def _toggle_symbols(self) -> None:
        self._symbols_toggle.setChecked(not self._symbols_toggle.isChecked())

    def _set_symbols_visible(self, visible: bool) -> None:
        if visible and self.width() < 1040 and self._agent_toolbar_button.isChecked():
            self._set_agent_visible(False)
        self._symbols_container.setVisible(visible)
        if visible:
            if self._workspace_splitter.sizes()[0] < 180:
                self._workspace_splitter.setSizes([220, max(280, self.width() - 250)])
            self._fit_side_panels()

    def _fit_side_panels(self) -> None:
        # Keep both panels usable at the minimum supported window size.
        if self.width() < 1040 and self._symbols_toggle.isChecked() and self._agent_toolbar_button.isChecked():
            self._symbols_toggle.setChecked(False)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_workspace_splitter"):
            self._fit_side_panels()

    def _refresh_symbols(self) -> None:
        if not hasattr(self, "_symbols_panel"):
            return
        selected = self._symbols_panel.currentItem()
        selected_name = selected.data(0, Qt.ItemDataRole.UserRole + 1) if selected else None
        self._symbols_panel.blockSignals(True)
        self._symbols_panel.clear()
        for name, type_name, line in self._editor.symbol_entries():
            line_text = TRANSLATIONS[self._language]["symbol_line"].format(line=line)
            item = QTreeWidgetItem([name, type_name, str(line)])
            item.setToolTip(0, f"{name}: {type_name} · {line_text}")
            item.setForeground(1, QColor("#a6a6a6"))
            item.setForeground(2, QColor("#999999"))
            item.setData(0, Qt.ItemDataRole.UserRole, line)
            item.setData(0, Qt.ItemDataRole.UserRole + 1, name)
            self._symbols_panel.addTopLevelItem(item)
            if name == selected_name:
                self._symbols_panel.setCurrentItem(item)
        self._symbols_panel.blockSignals(False)

    def _activate_symbol(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        line = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(line, int):
            self._editor.go_to_diagnostic({"line": line, "column": 1})

    def _find_next(self) -> None:
        search_text = self._find_input.text()
        if not search_text:
            self._status.set_message('find_empty')
            return
        match = self._editor.document().find(search_text, self._editor.textCursor())
        if match.isNull():
            match = self._editor.document().find(search_text)
        if match.isNull():
            self._status.set_message("find_missing", query=search_text)
            return
        self._editor.setTextCursor(match)
        self._status.set_message("find_found", query=search_text)

    def _replace_current(self) -> None:
        search_text = self._find_input.text()
        cursor = self._editor.textCursor()
        if cursor.hasSelection() and cursor.selectedText() == search_text:
            cursor.insertText(self._replace_input.text())
        self._find_next()

    def _replace_all(self) -> None:
        search_text = self._find_input.text()
        if not search_text:
            self._status.set_message('replace_empty')
            return
        replacement = self._replace_input.text()
        document = self._editor.document()
        cursor = document.find(search_text)
        replacements = 0
        edit_cursor = self._editor.textCursor()
        edit_cursor.beginEditBlock()
        while not cursor.isNull():
            cursor.insertText(replacement)
            replacements += 1
            cursor = document.find(search_text, cursor)
        edit_cursor.endEditBlock()
        self._status.set_message("replaced", count=replacements)

    def eventFilter(self, watched, event) -> bool:
        if watched is self._compile_button and event.type() == QEvent.Type.MouseButtonDblClick:
            self._compile_click_timer.stop()
            self._compile(force=True)
            return True
        return super().eventFilter(watched, event)

    def _schedule_compile(self) -> None:
        if self._compile_worker is None:
            self._compile_click_timer.start()

    def _compile(self, force: bool = False) -> None:
        if not self._check_target_health():
            self._status.setText("目标图已失效，草稿仍保留，可从更多菜单导出。")
            return
        if self._mcp_controller is not None:
            try:
                record = self._mcp_controller.register_graph(self._graph)
                source = self._editor.toPlainText()
                accepted = self._mcp_controller.submit(record.graph_id, source, source_revision(source),
                                                       "manual-" + uuid4().hex, origin="manual")
                self._manual_job_id = accepted["job"]["job_id"]
                self._status.setText("手动编译已提交，目标：" + self._graph_tabs.tabText(self._graph_tabs.currentIndex()))
                self._poll_manual_job(self._manual_job_id)
            except Exception as error:
                self._status.setText(str(error))
            return
        if self._compile_worker is not None:
            self._status.set_message('already_compiling')
            return
        self._append_log(
            TRANSLATIONS[self._language]["force_compile_requested"]
            if force
            else TRANSLATIONS[self._language]["compile_requested"]
        )
        if not self._save_source():
            return
        self._compile_request_id += 1
        self._compile_cancelled = False
        self._compile_forced = force
        self._compile_target_graph = self._graph
        self._compile_target_key = self._active_graph_key
        self._compile_source_snapshot = self._editor.toPlainText()
        self._compile_worker = _CompileWorker(self._compile_request_id, self._compile_source_snapshot)
        self._compile_worker.completed.connect(self._finish_compile)
        self._compile_worker.finished.connect(self._compile_worker.deleteLater)
        self._compile_button.setEnabled(False)
        self._status.set_message('compiling')
        self._compile_worker.start()

    def _cancel_compile(self) -> None:
        if self._manual_job_id and self._mcp_controller:
            self._mcp_controller.cancel_job(self._manual_job_id)
            return
        if self._compile_worker is None:
            return
        self._compile_cancelled = True
        self._status.set_message('cancel_requested')

    def _poll_manual_job(self, job_id: str) -> None:
        if self._manual_job_id != job_id or self._mcp_controller is None:
            return
        payload = self._mcp_controller.job(job_id)
        if payload["state"] in {"queued", "compiling", "lowering"}:
            QTimer.singleShot(100, lambda: self._poll_manual_job(job_id))
        else:
            self._manual_job_id = None
            if payload["state"] != "succeeded":
                self._append_log(f"Manual compile {payload['state']}: {payload.get('diagnostics', [])}")

    def _finish_compile(self, request_id: int, response: object) -> None:
        worker = self._compile_worker
        target_graph = self._compile_target_graph or self._graph
        target_key = self._compile_target_key
        self._compile_worker = None
        self._compile_button.setEnabled(True)
        if worker is not None and worker.isRunning():
            worker.wait()
        if self._compile_cancelled or request_id != self._compile_request_id:
            self._status.set_message('cancelled')
            self._append_log(TRANSLATIONS[self._language]["compile_cancelled_log"])
            return
        if isinstance(response, BaseException):
            diagnostic = {
                "code": "DSL3001",
                "severity": "Error",
                "message": f"Compiler worker failed: {response}",
                "suggestion": "Check the native compiler installation and retry.",
                "line": 1,
                "column": 1,
            }
            if target_key == self._active_graph_key:
                self._set_diagnostics((diagnostic,))
                self._diagnostic_index = 0
                self._show_diagnostic_status(diagnostic)
            else:
                runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
                runtime["diagnostics"] = (diagnostic,)
                self._graph_runtime[target_key] = runtime
            return
        if not hasattr(response, "diagnostics"):
            diagnostic = {
                "code": "DSL3001",
                "severity": "Error",
                "message": "Compiler returned an invalid response.",
                "suggestion": "Retry the compilation and check the native compiler installation.",
                "line": 1,
                "column": 1,
            }
            if target_key == self._active_graph_key:
                self._set_diagnostics((diagnostic,))
                self._diagnostic_index = 0
                self._show_diagnostic_status(diagnostic)
            else:
                runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
                runtime["diagnostics"] = (diagnostic,)
                self._graph_runtime[target_key] = runtime
            return
        if target_key == self._active_graph_key:
            self._set_diagnostics(response.diagnostics)
        else:
            runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
            runtime["diagnostics"] = tuple(response.diagnostics)
            self._graph_runtime[target_key] = runtime
        self._complete_compile(response, target_graph, target_key)

    def _complete_compile(self, response: Any, target_graph: Any | None = None, target_key: str | None = None) -> None:
        target_graph = target_graph or self._graph
        target_key = target_key or self._active_graph_key
        active = target_key == self._active_graph_key
        if response.success and self.mcp_source_for_graph(target_graph) != self._compile_source_snapshot:
            diagnostic = {"code": "revision_conflict", "severity": "Error", "line": 1, "column": 1,
                          "message": "编译期间目标源码已改变，结果未写入图。请重新编译。"}
            if active:
                self._set_diagnostics((diagnostic,))
                self._show_diagnostic_status(diagnostic)
            else:
                runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
                runtime["diagnostics"] = (diagnostic,)
                self._graph_runtime[target_key] = runtime
            return
        if response.success:
            try:
                node_count = self._api.lower_graph_ir(target_graph, response.graph_ir or {})
            except BaseException as error:
                diagnostic = {
                    "code": getattr(error, "code", "DSL3001"),
                    "severity": "Error",
                    "message": str(error),
                    "suggestion": getattr(error, "suggestion", "Check the Designer graph and generated node definitions."),
                    "line": 1,
                    "column": 1,
                }
                if active:
                    self._set_diagnostics((diagnostic,))
                    self._diagnostic_index = 0
                    self._show_diagnostic_status(diagnostic)
                    self._append_log(f"{diagnostic['code']}: {self._diagnostic_message(diagnostic)}")
                else:
                    runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
                    runtime["diagnostics"] = (diagnostic,)
                    self._graph_runtime[target_key] = runtime
                return
            source = self._compile_source_snapshot
            if active:
                self._status.set_message('compile_success', nodes=node_count)
                self._last_compile_node_count = node_count
                self._append_log(TRANSLATIONS[self._language]["compile_success_log"].format(nodes=node_count))
                self._last_successful_source = source
                self._last_graph_ir = response.graph_ir or {}
            else:
                runtime = self._graph_runtime.get(target_key) or self._load_graph_runtime(target_graph)
                runtime.update({
                    "source": source, "dirty": False, "last_compile_node_count": node_count,
                    "last_successful_source": source, "last_graph_ir": response.graph_ir or {}, "diagnostics": tuple(response.diagnostics),
                })
                self._graph_runtime[target_key] = runtime
            try:
                node_map = dict(self._api.load_graph_node_map(target_graph) or {})
                if active:
                    self._node_map.update(node_map)
                else:
                    self._graph_runtime[target_key]["node_map"] = node_map
            except DESIGNER_ERRORS:
                pass
            self._api.save_graph_source(target_graph, source, last_successful_source=source, graph_ir=response.graph_ir or {})
            if active and self._agent_result_state == "applied" and self._agent_applied_source == self._editor.toPlainText():
                self._agent_result_state = "compiled"
                self._refresh_agent_result_card()
            return
        diagnostic = response.diagnostics[0]
        if active:
            self._diagnostic_index = 0
            self._show_diagnostic_status(diagnostic)
            self._append_log(self._diagnostic_status_text(diagnostic))

    def _preview_graph(self) -> None:
        self._append_log(TRANSLATIONS[self._language]["preview_requested"])
        response = self._compile_source()
        if not response.success:
            diagnostic = response.diagnostics[0]
            self._diagnostic_index = 0
            self._show_diagnostic_status(diagnostic)
            return
        graph_ir = response.graph_ir or {}
        node_count = len(graph_ir.get("nodes", ()))
        output_id = graph_ir.get("output", "unknown")
        self._status.set_message('preview_success', nodes=node_count, output=output_id)
        self._append_log(TRANSLATIONS[self._language]["preview_log"].format(nodes=node_count, output=output_id))

    def _format_source(self) -> None:
        formatted = format_source(self._editor.toPlainText())
        if formatted == self._editor.toPlainText():
            self._status.set_message('already_formatted')
            return
        self._editor.setPlainText(formatted)
        self._status.set_message('formatted')

    def _compile_source(self):
        response = compile_source(self._editor.toPlainText(), context={})
        self._set_diagnostics(response.diagnostics)
        return response

    def mcp_source_snapshot(self) -> str:
        """Return this graph's in-memory source for revision-checked MCP jobs."""
        return self._editor.toPlainText()

    def mcp_source_for_graph(self, graph: Any) -> str:
        key = self._graph_key_for(graph)
        if key == self._active_graph_key:
            return self.mcp_source_snapshot()
        runtime = self._graph_runtime.get(key)
        if runtime is not None:
            return str(runtime.get("source", ""))
        return self._api.load_graph_source(graph) or ""

    def add_graph_tab(self, graph: Any, *, select: bool = True, tab_key: str | None = None) -> None:
        """Register a function graph without implicitly saving or compiling a draft.

        ``tab_key`` is the graph's verified persistent marker. It remains stable
        across repeated clicks even if Designer recreates a Python wrapper or
        reuses its single Function Graph child view for another property.
        """
        key = tab_key or self._graph_key_for(graph)
        self._tab_graphs[key] = graph
        for index in range(self._graph_tabs.count()):
            if self._graph_tabs.tabData(index) == key:
                self._graph_tabs.setTabText(index, self._graph_label(graph, tab_key=key, exclude_index=index))
                self._set_graph_tab_tooltip(index, key)
                if key == self._active_graph_key:
                    # setCurrentIndex emits no signal for the current tab.
                    # Refresh the wrapper without reloading the unsaved draft.
                    self._graph = graph
                if select:
                    self._graph_tabs.setCurrentIndex(index)
                return
        index = self._graph_tabs.addTab(self._graph_label(graph, tab_key=key))
        self._graph_tabs.setTabData(index, key)
        self._set_graph_tab_tooltip(index, key)
        if select:
            self._graph_tabs.setCurrentIndex(index)

    def _graph_label(self, graph: Any, *, tab_key: str | None = None,
                     exclude_index: int | None = None) -> str:
        try:
            label = self._api.function_graph_host_label(graph) or ""
        except BaseException:
            label = ""
        if not label:
            try:
                label = str(graph.getIdentifier() or "")
            except BaseException:
                label = ""
        if not label:
            label = "Function graph"
        key = tab_key or self._graph_key_for(graph)
        label = f"{label} [{graph_tab_code(key)}]"
        existing = {self._graph_tabs.tabText(i) for i in range(self._graph_tabs.count()) if i != exclude_index}
        candidate = label
        suffix = 2
        while candidate in existing:
            candidate = f"{label} ({suffix})"
            suffix += 1
        return candidate

    def _set_graph_tab_tooltip(self, index: int, key: str) -> None:
        full_id = ""
        if self._mcp_controller is not None:
            try:
                full_id = self._mcp_controller.graph_id_for_key(key) or ""
            except Exception:
                pass
        self._graph_tabs.setTabToolTip(index, f"{key}\nMCP graph_id: {full_id}" if full_id else key)

    def _show_graph_tab_menu(self, position) -> None:
        index = self._graph_tabs.tabAt(position)
        if index < 0:
            return
        menu = self._graph_tab_menu(index)
        menu.exec(self._graph_tabs.mapToGlobal(position))

    def _graph_tab_menu(self, index: int) -> QMenu:
        key = self._graph_tabs.tabData(index)
        menu = QMenu(self._graph_tabs)
        close = menu.addAction("关闭" if self._language == "zh" else "Close")
        close_others = menu.addAction("关闭其他标签页" if self._language == "zh" else "Close Other Tabs")
        close_right = menu.addAction("关闭右侧标签页" if self._language == "zh" else "Close Tabs to the Right")
        close_right.setEnabled(index < self._graph_tabs.count() - 1)
        close.triggered.connect(lambda: self._close_graph_tab_by_key(key))
        close_others.triggered.connect(lambda: self._close_graph_tabs([
            self._graph_tabs.tabData(i) for i in range(self._graph_tabs.count() - 1, -1, -1)
            if self._graph_tabs.tabData(i) != key
        ]))

        def close_tabs_to_right() -> None:
            index = next((i for i in range(self._graph_tabs.count())
                          if self._graph_tabs.tabData(i) == key), -1)
            if index >= 0:
                self._close_graph_tabs([self._graph_tabs.tabData(i)
                                        for i in range(self._graph_tabs.count() - 1, index, -1)])
        close_right.triggered.connect(close_tabs_to_right)
        return menu

    def _close_graph_tabs(self, keys: list[str]) -> None:
        for key in keys:
            if not self._close_graph_tab_by_key(key):
                break

    def _close_graph_tab_by_key(self, key: str) -> bool:
        index = next((i for i in range(self._graph_tabs.count())
                      if self._graph_tabs.tabData(i) == key), -1)
        return self._close_graph_tab(index) if index >= 0 else True

    def _close_graph_tab(self, index: int) -> bool:
        if index < 0 or index >= self._graph_tabs.count():
            return False
        key = self._graph_tabs.tabData(index)
        busy = self._agent_worker is not None or bool(self._agent_tool_pending) or self._compile_worker is not None
        if self._mcp_controller is not None:
            busy = busy or self._mcp_controller.has_active_job_for_key(key)
        if busy:
            self._status.setText("该标签有运行中的任务，请等待或停止后再关闭。" if self._language == "zh"
                                 else "This tab has a running task. Wait or stop it before closing.")
            return False
        if self._graph_tabs.count() == 1:
            self.close()
            return not self.isVisible()

        old_key = self._active_graph_key
        if key == old_key:
            self._capture_graph_runtime()
        runtime = self._graph_runtime.get(key)
        if runtime is not None and runtime.get("dirty"):
            self._graph_tabs.setCurrentIndex(index)
            choice = QMessageBox.question(
                self, TRANSLATIONS[self._language]["close_title"],
                TRANSLATIONS[self._language]["close_message"],
                QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard
                | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Save,
            )
            if choice == QMessageBox.StandardButton.Cancel or (
                choice == QMessageBox.StandardButton.Save and not self._save_source()
            ):
                old_index = next((i for i in range(self._graph_tabs.count())
                                  if self._graph_tabs.tabData(i) == old_key), -1)
                if old_index >= 0:
                    self._graph_tabs.setCurrentIndex(old_index)
                return False
        self._graph_tabs.removeTab(index)
        self._tab_graphs.pop(key, None)
        self._graph_runtime.pop(key, None)
        self._graph_health.pop(key, None)
        self.graph_tab_closed.emit(key)
        if key != old_key:
            old_index = next((i for i in range(self._graph_tabs.count())
                              if self._graph_tabs.tabData(i) == old_key), -1)
            if old_index >= 0:
                self._graph_tabs.setCurrentIndex(old_index)
        self._refresh_target_label()
        return True

    def _graph_key_for(self, graph: Any) -> str:
        """Return the Designer key, with a stable fallback for transient UI state."""
        try:
            value = self._api.graph_key(graph)
            if value is not None:
                return str(value)
        except BaseException:
            # A graph view can be half constructed while Designer creates it.
            # The fallback also keeps the standalone Qt UI harness lightweight.
            pass
        return f"transient-graph-{id(graph)}"

    def _select_graph_tab(self, index: int) -> None:
        if self._switching_graph or index < 0:
            return
        key = self._graph_tabs.tabData(index)
        if not isinstance(key, str) or key == self._active_graph_key:
            return
        if self._agent_worker is not None or self._agent_tool_pending:
            self._graph_tabs.blockSignals(True)
            try:
                for old_index in range(self._graph_tabs.count()):
                    if self._graph_tabs.tabData(old_index) == self._active_graph_key:
                        self._graph_tabs.setCurrentIndex(old_index)
                        break
            finally:
                self._graph_tabs.blockSignals(False)
            self._agent_status.setText("Agent 正在处理当前标签，请等待完成或停止后再切换。")
            return
        graph = self._tab_graphs.get(key)
        if graph is None:
            return
        self._capture_graph_runtime()
        self._compile_click_timer.stop()
        self._stop_output_type_probe()
        self._pos_probe_timer.stop()
        self._switching_graph = True
        try:
            self._graph = graph
            self._active_graph_key = key
            runtime = self._graph_runtime.get(key)
            if runtime is None:
                runtime = self._load_graph_runtime(graph)
                self._graph_runtime[key] = runtime
            self._restore_graph_runtime(runtime)
        finally:
            self._switching_graph = False
        self._refresh_target_label()

    def _capture_graph_runtime(self) -> None:
        if not hasattr(self, "_editor"):
            return
        self._graph_runtime[self._active_graph_key] = {
            "source": self._editor.toPlainText(),
            "dirty": self._source_dirty,
            "diagnostics": tuple(self._diagnostics),
            "last_successful_source": self._last_successful_source,
            "last_graph_ir": self._last_graph_ir,
            "last_compile_node_count": self._last_compile_node_count,
            "node_map": dict(getattr(self, "_node_map", {})),
            "agent_history": list(self._agent_history),
            "agent_session_cards": list(self._agent_session_cards),
            "agent_input": self._agent_input.toPlainText(),
            "agent_state": {name: getattr(self, name) for name in (
                "_agent_diff", "_agent_candidate_source", "_agent_candidate_base_source",
                "_agent_applied_source", "_agent_result_state", "_agent_repair_prompt")},
        }

    def _load_graph_runtime(self, graph: Any) -> dict[str, Any]:
        try:
            state = self._api.load_graph_state(graph)
        except DESIGNER_ERRORS:
            state = {}
        source = state.get("source") if isinstance(state.get("source"), str) else DEFAULT_SOURCE
        graph_ir = state.get("last_graph_ir")
        try:
            node_map = dict(self._api.load_graph_node_map(graph) or {})
        except DESIGNER_ERRORS:
            node_map = {}
        return {
            "source": source,
            "dirty": False,
            "diagnostics": (),
            "last_successful_source": state.get("last_successful_source"),
            "last_graph_ir": graph_ir if isinstance(graph_ir, dict) else None,
            "last_compile_node_count": None,
            "node_map": node_map,
            "agent_history": list(state.get("agent_history") or []),
            "agent_session_cards": list(state.get("agent_session") or []),
        }

    def _restore_graph_runtime(self, runtime: dict[str, Any]) -> None:
        self._editor.blockSignals(True)
        try:
            self._editor.setPlainText(str(runtime["source"]))
            self._editor.document().setModified(bool(runtime["dirty"]))
        finally:
            self._editor.blockSignals(False)
        self._source_dirty = bool(runtime["dirty"])
        self._last_successful_source = runtime.get("last_successful_source")
        self._last_graph_ir = runtime.get("last_graph_ir")
        self._last_compile_node_count = runtime.get("last_compile_node_count")
        self._node_map = dict(runtime.get("node_map", {}))
        self._agent_history = list(runtime.get("agent_history", []))
        self._agent_session_cards = list(runtime.get("agent_session_cards", []))
        self._agent_input.setPlainText(str(runtime.get("agent_input", "")))
        agent_state = runtime.get("agent_state", {})
        for name, default in (("_agent_diff", None), ("_agent_candidate_source", None),
                              ("_agent_candidate_base_source", None), ("_agent_applied_source", None),
                              ("_agent_result_state", ""), ("_agent_repair_prompt", "")):
            setattr(self, name, agent_state.get(name, default))
        self._clear_agent_cards()
        for message in self._agent_session_cards:
            self._append_agent_card(message["role"], message["content"], message["style"], persist=False)
        self._set_diagnostics(tuple(runtime.get("diagnostics", ())))
        self._set_source_dirty(self._source_dirty)
        self._refresh_symbols()
        self._refresh_agent_result_card()
        self._output_probe_original = None
        self._output_probe_candidate = None
        self._output_probe_index = 0
        self._output_probe_allowed = []
        self._output_probe_active = False
        self._start_output_type_probe()
        self._pos_probe_attempts = 0
        self._start_pos_input_probe()

    def graph_runtime_key(self) -> str:
        """Expose the target identity for plugin and MCP task routing."""
        return self._active_graph_key

    def apply_mcp_job_for_graph(self, graph: Any, job: Any) -> None:
        key = self._graph_key_for(graph)
        if key != self._active_graph_key:
            runtime = self._graph_runtime.get(key) or self._load_graph_runtime(graph)
            runtime["diagnostics"] = tuple(getattr(job, "diagnostics", ()))
            if str(getattr(job, "state", "failed")) == "succeeded":
                runtime["source"] = str(getattr(job, "source", runtime["source"]))
                runtime["dirty"] = False
                result = getattr(job, "result", {})
                if isinstance(result, dict):
                    runtime["last_graph_ir"] = result.get("graph_ir")
                    runtime["last_compile_node_count"] = result.get("node_count")
                runtime["last_successful_source"] = runtime["source"]
            self._graph_runtime[key] = runtime
            return
        self.apply_mcp_job_result(job)

    def apply_mcp_job_result(self, job: Any) -> None:
        """Reflect a main-thread MCP job result without changing another graph's UI."""
        diagnostics = tuple(getattr(job, "diagnostics", ()))
        if diagnostics:
            self._set_diagnostics(diagnostics)
        state = str(getattr(job, "state", "failed"))
        if state == "succeeded":
            source = getattr(job, "source", "")
            if isinstance(source, str):
                self._editor.setPlainText(source)
            result = getattr(job, "result", {})
            self._last_successful_source = source if isinstance(source, str) else self._last_successful_source
            self._last_graph_ir = result.get("graph_ir") if isinstance(result, dict) else self._last_graph_ir
            node_count = result.get("node_count", 0) if isinstance(result, dict) else 0
            self._last_compile_node_count = int(node_count) if isinstance(node_count, int) else None
            self._editor.document().setModified(False)
            self._set_source_dirty(False)
            origin = {"manual": "手动", "agent": "内置 Agent", "mcp": "外部 MCP"}.get(getattr(job, "origin", "mcp"), "编译")
            self._status.setText(f"{origin}编译成功：{node_count} 个节点。")
            self._append_log(f"{origin}编译成功：{node_count} 个节点。")
            self._capture_graph_runtime()
            return
        if diagnostics:
            self._diagnostic_index = 0
            self._show_diagnostic_status(diagnostics[0])
        else:
            self._status.setText(f"MCP job {state}.")
        self._append_log(f"MCP job {getattr(job, 'job_id', '<unknown>')} finished: {state}.")
        self._capture_graph_runtime()

    def _set_diagnostics(self, diagnostics: tuple[dict[str, Any], ...]) -> None:
        self._diagnostics = diagnostics
        self._diagnostic_index = -1
        self._editor.set_diagnostics(self._display_diagnostics())
        self._refresh_diagnostics_panel()

    def _display_diagnostics(self) -> tuple[dict[str, Any], ...]:
        return tuple(
            {**diagnostic, "message": self._diagnostic_message(diagnostic)}
            for diagnostic in self._diagnostics
        )

    def _diagnostic_status_text(self, diagnostic: dict[str, Any], include_index: bool = False) -> str:
        location = ""
        if "line" in diagnostic and "column" in diagnostic:
            location = " " + TRANSLATIONS[self._language]["line_column"].format(
                line=diagnostic["line"],
                column=diagnostic["column"],
            )
        index = ""
        if include_index:
            if self._language == "zh":
                index = f"诊断 {self._diagnostic_index + 1}/{len(self._diagnostics)}："
            else:
                index = f"Diagnostic {self._diagnostic_index + 1}/{len(self._diagnostics)}: "
        return f"{index}{diagnostic.get('code', '')}{location}: {self._diagnostic_message(diagnostic)}"

    def _show_diagnostic_status(self, diagnostic: dict[str, Any], include_index: bool = False) -> None:
        self._status.setText(self._diagnostic_status_text(diagnostic, include_index))

    def _diagnostic_message(self, diagnostic: dict[str, Any]) -> str:
        message = str(diagnostic.get("message", ""))
        if self._language != "zh":
            return message
        code = diagnostic.get("code")
        if code == "DSL9002":
            return "DSL 编译完成。"
        if code == "DSL9010":
            count = message.removeprefix("Inserted ").removesuffix(" explicit integer-to-float conversion node(s).")
            return f"已插入 {count} 个显式整数到浮点转换节点。"
        if code == "DSL9011":
            return "函数图规模较大，将使用受限的稳定网格布局。"
        if code == "DSL9020":
            return "函数图已生成，可在 Designer 中查看节点布局。"
        return _DIAGNOSTIC_MESSAGES_ZH.get(str(code), message)

    def _refresh_diagnostics_panel(self, _checked: bool = False) -> None:
        self._diagnostics_panel.clear()
        diagnostics = self._diagnostics
        errors = sum(diagnostic.get("severity") == "Error" for diagnostic in diagnostics)
        warnings = sum(diagnostic.get("severity") == "Warning" for diagnostic in diagnostics)
        self._diagnostics_summary.setText(
            TRANSLATIONS[self._language]["diagnostics"].format(errors=errors, warnings=warnings)
            if diagnostics
            else TRANSLATIONS[self._language]["diagnostics_empty"]
        )
        for diagnostic in diagnostics:
            if self._errors_only_toggle.isChecked() and diagnostic.get("severity") != "Error":
                continue
            location = ""
            if "line" in diagnostic and "column" in diagnostic:
                location = TRANSLATIONS[self._language]["line_column"].format(
                    line=diagnostic["line"],
                    column=diagnostic["column"],
                ) + ": "
            item = QListWidgetItem(f"{location}{diagnostic['code']} \u2014 {self._diagnostic_message(diagnostic)}")
            item.setData(Qt.ItemDataRole.UserRole, diagnostic)
            self._diagnostics_panel.addItem(item)
        self._diagnostics_panel.setVisible(self._diagnostics_summary.isChecked() and bool(diagnostics))

    def _append_log(self, message: str) -> None:
        self._log_panel.appendPlainText(message)

    def _copy_diagnostics(self) -> None:
        lines = []
        for diagnostic in self._diagnostics:
            location = ""
            if "line" in diagnostic and "column" in diagnostic:
                location = " " + TRANSLATIONS[self._language]["line_column"].format(
                    line=diagnostic["line"],
                    column=diagnostic["column"],
                )
            lines.append(
                f"[{diagnostic.get('severity', 'Info')}] {diagnostic.get('code', '')}{location}: "
                f"{self._diagnostic_message(diagnostic)}"
            )
        QApplication.clipboard().setText("\n".join(lines) if lines else TRANSLATIONS[self._language]["no_diagnostics"])
        self._status.set_message('copied_diagnostics')

    def _copy_graph_ir(self) -> None:
        if not self._last_graph_ir:
            self._status.set_message('no_graph_ir')
            return
        QApplication.clipboard().setText(json.dumps(self._last_graph_ir, ensure_ascii=False, indent=2))
        self._status.set_message('copied_graph_ir')

    def _activate_diagnostic(self, item: QListWidgetItem) -> None:
        diagnostic = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(diagnostic, dict):
            self._editor.go_to_diagnostic(diagnostic)
