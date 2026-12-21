"""High-level boundary to the native compiler extension."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import importlib
import json
from pathlib import Path
import sys
from typing import Any


@dataclass(frozen=True)
class CompileResponse:
    success: bool
    diagnostics: tuple[dict[str, Any], ...]
    graph_ir: dict[str, Any] | None = None


def compile_source(source: str, context: dict[str, Any]) -> CompileResponse:
    """Compile source through Rust, without retaining a Python compiler fallback."""
    module_directory = Path(__file__).with_name("native")
    integrity_error = native_integrity_error(module_directory)
    if integrity_error is not None:
        return CompileResponse(success=False, diagnostics=(integrity_error,))
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        dsl_compiler = importlib.import_module("dsl_compiler")
    except ImportError:
        return CompileResponse(
            success=False,
            diagnostics=(
                {
                    "code": "DSL9001",
                    "severity": "Error",
                    "message": "Native compiler module is not installed.",
                    "suggestion": "Install the complete DSL plugin package, then restart Designer.",
                },
            ),
        )

    result = dsl_compiler.compile(source, context)
    return CompileResponse(
        success=result["success"],
        diagnostics=tuple(result["diagnostics"]),
        graph_ir=result.get("graph_ir"),
    )


def language_metadata() -> dict[str, Any] | None:
    """Read compiler-authoritative language metadata without invoking Designer APIs."""
    module_directory = Path(__file__).with_name("native")
    if native_integrity_error(module_directory) is not None:
        return None
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        dsl_compiler = importlib.import_module("dsl_compiler")
        metadata = dsl_compiler.get_language_metadata()
    except (AttributeError, ImportError):
        return None
    return metadata if isinstance(metadata, dict) else None


def native_editor_startup_error() -> dict[str, Any] | None:
    """Check the native editor dependency before creating UI or graph state."""
    module_directory = Path(__file__).with_name("native")
    diagnostic = native_integrity_error(module_directory)
    if diagnostic is not None:
        return diagnostic
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        module = importlib.import_module("dsl_compiler")
    except (ImportError, OSError):
        return _integrity_diagnostic(
            "DSL9001",
            "Native compiler module could not be loaded.",
            "Install the matching DSL package, then restart Designer.",
        )
    required = (
        "get_language_metadata", "declared_symbols", "completion_candidates",
        "format_source", "editor_identifier_ranges", "editor_matching_bracket",
        "editor_is_identifier",
    )
    if any(not callable(getattr(module, name, None)) for name in required):
        return _integrity_diagnostic(
            "DSL9007",
            "The loaded native compiler does not provide the required editor services.",
            "Install the matching DSL package, then restart Designer.",
        )
    return None


def native_format_source(source: str) -> str | None:
    """Format source through the native language service when it is staged."""
    module_directory = Path(__file__).with_name("native")
    if native_integrity_error(module_directory) is not None:
        return None
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        result = importlib.import_module("dsl_compiler").format_source(source)
    except (AttributeError, ImportError):
        return None
    return result if isinstance(result, str) else None


def native_completion_candidates(source: str, prefix: str) -> list[str] | None:
    """Return native completion candidates, or None for an older native module."""
    module_directory = Path(__file__).with_name("native")
    if native_integrity_error(module_directory) is not None:
        return None
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        result = importlib.import_module("dsl_compiler").completion_candidates(source, prefix)
    except (AttributeError, ImportError):
        return None
    return result if isinstance(result, list) and all(isinstance(item, str) for item in result) else None


def native_declared_symbols(source: str) -> list[tuple[str, str, int]] | None:
    """Return native source symbols, or None for an older native module."""
    module_directory = Path(__file__).with_name("native")
    if native_integrity_error(module_directory) is not None:
        return None
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        result = importlib.import_module("dsl_compiler").declared_symbols(source)
    except (AttributeError, ImportError):
        return None
    if not isinstance(result, list):
        return None
    symbols: list[tuple[str, str, int]] = []
    for entry in result:
        if isinstance(entry, tuple) and len(entry) == 3 and isinstance(entry[0], str) and isinstance(entry[1], str) and isinstance(entry[2], int):
            symbols.append(entry)
        else:
            return None
    return symbols


def _native_module() -> Any | None:
    module_directory = Path(__file__).with_name("native")
    if native_integrity_error(module_directory) is not None:
        return None
    try:
        if str(module_directory) not in sys.path:
            sys.path.insert(0, str(module_directory))
        return importlib.import_module("dsl_compiler")
    except ImportError:
        return None


def native_agent_call(function_name: str, value: str) -> str | None:
    module = _native_module()
    if module is None or not hasattr(module, function_name):
        return None
    try:
        return getattr(module, function_name)(value)
    except ValueError as error:
        raise ValueError(str(error)) from error


def native_agent_models_url(base_url: str) -> str | None:
    module = _native_module()
    if module is None or not hasattr(module, "agent_models_url"):
        return None
    try:
        return module.agent_models_url(base_url)
    except ValueError as error:
        raise ValueError(str(error)) from error


def native_extract_dsl_source(response: str) -> str | None:
    module = _native_module()
    if module is None or not hasattr(module, "extract_single_dsl_block"):
        return None
    return module.extract_single_dsl_block(response)


def native_texture_sample_slots(source: str) -> set[int] | None:
    module = _native_module()
    if module is None or not hasattr(module, "texture_sample_slots"):
        return None
    result = module.texture_sample_slots(source)
    return {int(slot) for slot in result} if isinstance(result, list) else None


def native_texture_slot_assumption_line(source: str) -> str | None:
    module = _native_module()
    if module is None or not hasattr(module, "texture_slot_assumption_line"):
        return None
    result = module.texture_slot_assumption_line(source)
    return result if isinstance(result, str) else ""


def native_missing_texture_slot_assumptions(source: str, slots: set[int]) -> set[int] | None:
    module = _native_module()
    if module is None or not hasattr(module, "missing_texture_slot_assumptions"):
        return None
    result = module.missing_texture_slot_assumptions(source, sorted(slots))
    return {int(slot) for slot in result} if isinstance(result, list) else None


def native_decode_persisted_state(description: str) -> dict[str, Any] | None:
    module = _native_module()
    if module is None or not hasattr(module, "decode_persisted_dsl_state"):
        return None
    result = module.decode_persisted_dsl_state(description)
    if not isinstance(result, str):
        return {}
    try:
        value = json.loads(result)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def native_validate_designer_graph_ir(graph_ir: dict[str, Any]) -> str | None:
    module = _native_module()
    if module is None or not hasattr(module, "validate_designer_graph_ir"):
        return None
    try:
        module.validate_designer_graph_ir(json.dumps(graph_ir, ensure_ascii=False, separators=(",", ":")))
    except ValueError as error:
        return str(error)
    return ""


def native_large_designer_layout(nodes: list[dict[str, Any]]) -> dict[int, tuple[float, float]] | None:
    module = _native_module()
    if module is None or not hasattr(module, "plan_large_designer_layout"):
        return None
    try:
        result = json.loads(module.plan_large_designer_layout(json.dumps(nodes, separators=(",", ":"))))
    except (ValueError, json.JSONDecodeError):
        return None
    if not isinstance(result, dict):
        return None
    positions: dict[int, tuple[float, float]] = {}
    for node_id, position in result.items():
        if not isinstance(position, dict):
            return None
        try:
            positions[int(node_id)] = (float(position["x"]), float(position["y"]))
        except (KeyError, TypeError, ValueError):
            return None
    return positions


def native_editor_identifier_ranges(source: str, identifier: str) -> list[tuple[int, int]] | None:
    module = _native_module()
    if module is None or not hasattr(module, "editor_identifier_ranges"):
        return None
    result = module.editor_identifier_ranges(source, identifier)
    if not isinstance(result, list):
        return None
    ranges: list[tuple[int, int]] = []
    for entry in result:
        if isinstance(entry, tuple) and len(entry) == 2:
            ranges.append((int(entry[0]), int(entry[1])))
    return ranges


def native_editor_matching_bracket(source: str, position: int) -> int | None:
    module = _native_module()
    if module is None or not hasattr(module, "editor_matching_bracket"):
        return None
    result = module.editor_matching_bracket(source, position)
    return result if isinstance(result, int) else None


def native_editor_is_identifier(value: str, allow_dollar: bool) -> bool | None:
    module = _native_module()
    if module is None or not hasattr(module, "editor_is_identifier"):
        return None
    result = module.editor_is_identifier(value, allow_dollar)
    return result if isinstance(result, bool) else None


def native_integrity_error(
    module_directory: Path,
    *,
    plugin_version: str | None = None,
    python_version: str | None = None,
) -> dict[str, Any] | None:
    """Validate staged native metadata before importing a binary extension."""
    manifest_path = module_directory / "native_manifest.json"
    if not manifest_path.is_file():
        return _integrity_diagnostic(
            "DSL9003",
            "Native compiler integrity manifest is missing.",
            "Reinstall the complete DSL plugin package, then restart Designer.",
        )
    try:
        # Tolerate a UTF-8 BOM written by Windows PowerShell 5.1 (-Encoding utf8).
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return _integrity_diagnostic(
            "DSL9003",
            "Native compiler integrity manifest is invalid.",
            "Reinstall the complete DSL plugin package, then restart Designer.",
        )
    module_name = manifest.get("module")
    expected_hash = manifest.get("sha256")
    if not isinstance(module_name, str) or not isinstance(expected_hash, str) or len(expected_hash) != 64:
        return _integrity_diagnostic(
            "DSL9003",
            "Native compiler integrity manifest is incomplete.",
            "Reinstall the complete DSL plugin package, then restart Designer.",
        )
    module_path = module_directory / module_name
    if not module_path.is_file():
        return _integrity_diagnostic(
            "DSL9001",
            "Native compiler module is not installed.",
            "Install the complete DSL plugin package, then restart Designer.",
        )
    try:
        actual_hash = hashlib.sha256(module_path.read_bytes()).hexdigest().upper()
    except OSError:
        return _integrity_diagnostic(
            "DSL9003",
            "Native compiler module could not be read for integrity validation.",
            "Reinstall the DSL plugin package and ensure the plugin directory is readable.",
        )
    if actual_hash != expected_hash.upper():
        return _integrity_diagnostic(
            "DSL9004",
            "Native compiler hash does not match the staged integrity manifest.",
            "Reinstall an unmodified DSL.sdplugin package.",
        )
    expected_plugin_version = manifest.get("plugin_version")
    current_plugin_version = plugin_version or _plugin_version()
    if not isinstance(expected_plugin_version, str) or expected_plugin_version != current_plugin_version:
        return _integrity_diagnostic(
            "DSL9005",
            f"Native compiler and plugin versions do not match (plugin: {current_plugin_version}; native: {expected_plugin_version}).",
            "Reinstall the matching DSL plugin package, then restart Designer.",
        )
    expected_python_version = manifest.get("python_version")
    current_python_version = python_version or f"{sys.version_info.major}.{sys.version_info.minor}"
    if not isinstance(expected_python_version, str) or expected_python_version != current_python_version:
        return _integrity_diagnostic(
            "DSL9006",
            "Native compiler Python ABI does not match this Designer Python runtime.",
            "Install a package built with this Designer version's Python runtime.",
        )
    if manifest.get("native_api_version") != 1:
        return _integrity_diagnostic(
            "DSL9007",
            "The staged native compiler does not match the current plugin API.",
            "Rebuild the compiler or install the matching DSL package, then restart Designer.",
        )
    return None


def _plugin_version() -> str:
    manifest_path = Path(__file__).parent.parent / "pluginInfo.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        version = manifest.get("version")
    except (OSError, json.JSONDecodeError):
        version = None
    return version if isinstance(version, str) else "unknown"


def _integrity_diagnostic(code: str, message: str, suggestion: str) -> dict[str, Any]:
    return {"code": code, "severity": "Error", "message": message, "suggestion": suggestion}
