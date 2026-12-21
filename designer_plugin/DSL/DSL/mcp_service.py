"""Designer-main-thread controller for the DSL MCP bridge."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import threading
import time
from typing import Any, Callable
from uuid import uuid4

from .compiler import compile_source, language_metadata, native_texture_sample_slots
from .source_guidance import sample_input_annotation_issues
from .help_content import EDITOR_FUNCTIONS, load_examples
from .mcp_bridge import McpBridgeError
from .graph_parameters import GraphParameterError, PARAMETER_TYPES, parameter_spec


MAX_SOURCE_BYTES = 256 * 1024
ACTIVE_STATES = {"queued", "compiling", "lowering"}
COMPILER_LIMITS_RULE = (
    "Use the compiler resource limits and host capabilities reported by the current tool results."
)


def source_revision(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def graph_tab_code(graph_key: str) -> str:
    """Short, stable display code; graph_id remains the write authority."""
    return hashlib.sha256(graph_key.encode("utf-8")).hexdigest()[:8].upper()


@dataclass
class _GraphRecord:
    graph_id: str
    graph: Any
    graph_key: str
    created_at: float
    host: str = "unresolved"


@dataclass
class _Job:
    job_id: str
    request_id: str
    graph_id: str
    source: str
    base_revision: str
    created_at: float
    state: str = "queued"
    diagnostics: list[dict[str, Any]] = field(default_factory=list)
    result: dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False
    origin: str = "mcp"


class DslMcpController:
    """Owns graph identities and asynchronous compile jobs for MCP clients.

    ``schedule`` must invoke its callable on the Designer UI thread.  The
    controller only reads/writes Designer graph objects from that thread.
    """

    def __init__(
        self,
        api: Any,
        ui_manager: Any,
        schedule: Callable[[Callable[[], None]], None],
        source_for_graph: Callable[[Any], str] | None = None,
        on_result: Callable[[Any, _Job], None] | None = None,
        editor_graph_key: Callable[[], str | None] | None = None,
    ) -> None:
        self._api = api
        self._ui_manager = ui_manager
        self._schedule = schedule
        self._source_for_graph = source_for_graph
        self._on_result = on_result
        self._editor_graph_key = editor_graph_key
        self._graphs: dict[str, _GraphRecord] = {}
        self._graph_ids_by_key: dict[str, str] = {}
        self._jobs: dict[str, _Job] = {}
        self._request_jobs: dict[str, str] = {}
        self._parameter_requests: dict[str, tuple[str, dict[str, Any]]] = {}
        self._lock = threading.RLock()
        self._closed = False

    def close(self) -> None:
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                if job.state in ACTIVE_STATES:
                    job.cancelled = True
                    job.state = "cancelled"

    def observe_current_graph(self) -> _GraphRecord | None:
        graph = self._ui_manager.getCurrentGraph()
        if graph is None or not self._api.is_function_graph(graph):
            return None
        try:
            return self.register_graph(graph)
        except McpBridgeError:
            return None

    def _graph_key(self, graph: Any) -> str:
        try:
            key = getattr(self._api, "mcp_graph_key", self._api.graph_key)(graph)
        except Exception as error:
            raise McpBridgeError("graph_unavailable", f"Cannot read target identity: {error}", 409) from error
        if not key:
            raise McpBridgeError("graph_not_initialized", "Open DSL on the target graph before using MCP.", 409)
        return key

    def register_graph(self, graph: Any) -> _GraphRecord:
        graph_key = self._graph_key(graph)
        graph_id = self._graph_ids_by_key.get(graph_key)
        if graph_id is not None:
            record = self._graphs[graph_id]
            # Retain the originally registered reference. A copied graph can
            # temporarily carry the same UUID until opened through DSL.
            return record
        record = _GraphRecord(
            graph_id=f"graph_{uuid4().hex}",
            graph=graph,
            graph_key=graph_key,
            created_at=time.time(),
        )
        self._graphs[record.graph_id] = record
        self._graph_ids_by_key[graph_key] = record.graph_id
        return record

    def status(self) -> dict[str, Any]:
        active = self.observe_current_graph()
        metadata = language_metadata()
        return {
            "protocol_version": "1.0",
            "bridge": "running",
            "active_graph_id": active.graph_id if active else None,
            "editor_active_graph_id": self._editor_active_id(),
            "active_graph_type": self._api.graph_type_label(active.graph) if active else None,
            "compiler_available": metadata is not None,
            "agent_enabled": True,
            "compiler_limits": (metadata or {}).get("compiler_limits", {}),
            "jobs": {state: sum(job.state == state for job in self._jobs.values()) for state in (
                "queued", "compiling", "lowering", "succeeded", "failed", "cancelled", "conflict"
            )},
        }

    def contract(self, section: str = "all") -> dict[str, Any]:
        allowed = {"all", "rules", "syntax", "functions", "examples"}
        if section not in allowed:
            raise McpBridgeError("invalid_section", "section must be all, rules, syntax, functions, or examples.")
        metadata = language_metadata() or {}
        help_by_name = {item.name: item for item in EDITOR_FUNCTIONS}
        live_functions: list[dict[str, Any]] = []
        for builtin in metadata.get("builtin_signatures", ()):
            if not isinstance(builtin, dict) or not isinstance(builtin.get("name"), str):
                continue
            name = builtin["name"]
            help_item = help_by_name.get(name)
            live_functions.append({
                "name": name,
                "signature": builtin.get("signature", name),
                "return_type": builtin.get("return_type"),
                "designer_definition": builtin.get("designer_definition"),
                "input_properties": builtin.get("input_properties", ()),
                "description": help_item.description_zh if help_item else builtin.get("description", ""),
                "example": help_item.example if help_item else None,
            })
        result: dict[str, Any] = {
            "protocol_version": "1.0",
            "compiler_contract_revision": source_revision(json.dumps(metadata, sort_keys=True, ensure_ascii=False)),
            "compiler_limits": metadata.get("compiler_limits", {}),
            "rules": {
                "compilation_limits": COMPILER_LIMITS_RULE,
                "graph_parameters": "To create user Graph Parameters, call dsl_get_graph_parameters(graph_id) first. Confirm its target owning Substance graph, then call dsl_create_graph_parameter with its parameters_revision as expected_parameters_revision and a unique request_id. Set identifier, type and default_value, and optional min/max/clamp/step/visible_if/label/group. Existing identifiers are never overwritten. Read these parent Substance graph parameters through typed get_* calls such as get_float(\"strength\") in DSL, then compile separately. On a parameter revision conflict re-read before retrying. Visible If uses Designer expressions such as input.enabled, not DSL source.",
                "source": "Submit a complete DSL program with explicit declarations and exactly one return.",
                "submission": "Use graph_id and expected_revision returned by dsl_get_graph_context. A revision conflict must be re-read before retrying.",
                "target": "Keep the user-selected graph_id for the whole task. active_graph_id refers to Designer; editor_active_graph_id refers to the DSL tab. Never retarget a pending task because either selection changes.",
                "control_flow": "set/isdefined names are non-empty string literals; sequence evaluates first before last; while requires bool exit condition, matching init/body types, and an integer literal maximum; -1 disables the limit.",
                "repair": "Read structured diagnostics after a failed job, modify the submitted source, then submit a new revision. Do not retry an unchanged source.",
                "visual_preview": "Do not request dsl_get_graph_preview routinely after compilation. expected_inputs.sampling only means sampler nodes are allowed; texture-slot comments and preview.available do not prove image inputs are connected. This MCP service does not currently verify individual host image connections. For sample_gray/sample_color source, require independent confirmation that the needed host inputs are connected before judging the preview; if unknown or missing, skip visual evaluation and report that appearance is unverified. For source independent of sampled image inputs, use an on-demand preview to iterate when visual feedback is useful. A successful compile or returned PNG alone does not prove visual correctness.",
                "source_comments": "If source calls sample_gray or sample_color, its first line must map EVERY sampled slot as // Agent texture slots: 0=role, 1=role. Before code, add one // Input N: connect=<required image>; purpose=<how the sample is used>; notes=<range, color space, or assumptions> line for each slot. These are requirements for the user, not proof that inputs are connected. Add a nearby // Parameter name: <purpose, useful range or units, adjustment effect> comment for each user-tunable value or graph input; distinguish adjustable settings from intermediate calculations. Preserve and update these comments when revising source.",
            },
            "syntax": {"types": metadata.get("types", ()), "keywords": metadata.get("keywords", ())},
            "functions": live_functions,
            "examples": load_examples(),
            "graph_parameter_types": list(PARAMETER_TYPES),
        }
        if section == "all":
            return result
        return {"protocol_version": "1.0", "compiler_limits": result["compiler_limits"], section: result[section]}

    def validate_source(self, source: str) -> dict[str, Any]:
        if not isinstance(source, str) or not source.strip():
            raise McpBridgeError("invalid_source", "source must be a non-empty DSL string.")
        if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
            raise McpBridgeError("source_too_large", "source exceeds the 256 KiB limit.")
        issues = self._sample_annotation_issues(source)
        if issues:
            return {
                "success": False,
                "diagnostics": [{"code": "DSL_DOC001", "severity": "Error", "message": issue,
                                 "line": 1, "column": 1} for issue in issues],
                "graph_ir": None,
                "compiler_contract_revision": source_revision(json.dumps(language_metadata() or {}, sort_keys=True, ensure_ascii=False)),
            }
        response = compile_source(source, context={})
        return {
            "success": bool(getattr(response, "success", False)),
            "diagnostics": list(getattr(response, "diagnostics", ())),
            "graph_ir": getattr(response, "graph_ir", None),
            "compiler_contract_revision": source_revision(json.dumps(language_metadata() or {}, sort_keys=True, ensure_ascii=False)),
        }

    @staticmethod
    def _sample_annotation_issues(source: str) -> list[str]:
        slots = native_texture_sample_slots(source)
        return sample_input_annotation_issues(source, slots) if slots is not None else []

    def list_graphs(self) -> dict[str, Any]:
        active = self.observe_current_graph()
        graphs = [self._graph_summary(record, active is not None and record.graph_id == active.graph_id) for record in self._graphs.values()]
        return {"graphs": graphs, "active_graph_id": active.graph_id if active else None,
                "editor_active_graph_id": self._editor_active_id(),
                "target_rule": "Choose graph_id explicitly; active_graph_id is Designer, editor_active_graph_id is the DSL tab."}

    def _editor_active_id(self) -> str | None:
        key = self._editor_graph_key() if self._editor_graph_key else None
        return self._graph_ids_by_key.get(key) if key else None

    def graph_id_for_key(self, graph_key: str) -> str | None:
        return self._graph_ids_by_key.get(graph_key)

    def has_active_job_for_key(self, graph_key: str) -> bool:
        graph_id = self._graph_ids_by_key.get(graph_key)
        with self._lock:
            return any(job.graph_id == graph_id and job.state in ACTIVE_STATES
                       for job in self._jobs.values()) if graph_id else False

    def graph_context(self, graph_id: str) -> dict[str, Any]:
        record = self._record(graph_id)
        source = self._source(record.graph)
        host = self._resolve_host(record)
        capabilities = getattr(self._api, "function_input_capabilities", lambda graph: (False, False))(
            record.graph
        )
        return {
            **self._graph_summary(record, self._is_active(record)),
            "source": source,
            "revision": source_revision(source),
            "host_path": host,
            "expected_inputs": {"pos": bool(capabilities[0]), "sampling": bool(capabilities[1])},
            "last_jobs": [self._job_payload(job, include_source=False) for job in self._jobs.values() if job.graph_id == graph_id][-5:],
        }

    def graph_preview(self, graph_id: str) -> dict[str, Any]:
        """Capture one registered graph's host output without modifying its package."""
        record = self._record(graph_id)
        with self._lock:
            if any(job.graph_id == graph_id and job.state in ACTIVE_STATES
                   for job in self._jobs.values()):
                raise McpBridgeError("graph_busy", "Wait for this graph's compile job to finish before preview.", 409)
        from .visual_preview import PreviewError, capture_graph_preview

        editor_revision = source_revision(self._source(record.graph))
        state_reader = getattr(self._api, "load_graph_state", None)
        state = state_reader(record.graph) if callable(state_reader) else {}
        successful_source = state.get("last_successful_source") if isinstance(state, dict) else None
        try:
            result = capture_graph_preview(record.graph)
        except PreviewError as error:
            raise McpBridgeError(error.code, str(error), 409) from error
        return {"graph_id": graph_id, "editor_revision": editor_revision,
                "compiled_source_revision": source_revision(successful_source)
                if isinstance(successful_source, str) else None,
                "sampled_input_connections": "unverified",
                "visual_reliability_note": "If DSL samples image inputs, verify that the required host inputs are connected before judging this image. The preview alone does not establish visual correctness.",
                **result}

    def graph_parameters(self, graph_id: str) -> dict[str, Any]:
        record = self._record(graph_id)
        try:
            owner = self._api.graph_parameter_owner(record.graph)
            return {"graph_id": graph_id, **self._api.read_graph_parameters(owner)}
        except GraphParameterError as error:
            raise McpBridgeError(error.code, str(error), 409, error.details) from error

    def create_graph_parameter(
        self, graph_id: str, identifier: str, type: str, default_value: Any,
        expected_parameters_revision: str, request_id: str,
        min: Any = None, max: Any = None, clamp: Any = None, step: Any = None,
        visible_if: Any = None, label: Any = None, group: Any = None,
    ) -> dict[str, Any]:
        if self._closed:
            raise McpBridgeError("service_closed", "Compilation manager has stopped.", 409)
        if not isinstance(request_id, str) or not request_id or len(request_id) > 128:
            raise McpBridgeError("invalid_request_id", "request_id must be a non-empty string of at most 128 characters.")
        if not isinstance(expected_parameters_revision, str) or not expected_parameters_revision:
            raise McpBridgeError("missing_parameters_revision", "Read parameters_revision before creating a parameter.")
        record = self._record(graph_id)
        try:
            spec = parameter_spec(identifier, type, default_value, min=min, max=max, clamp=clamp,
                                  step=step, visible_if=visible_if, label=label, group=group)
            fingerprint = source_revision(json.dumps({"graph_id": graph_id, "spec": spec,
                                                      "revision": expected_parameters_revision}, sort_keys=True))
            previous = self._parameter_requests.get(request_id)
            if previous is not None:
                if previous[0] != fingerprint:
                    raise McpBridgeError("request_id_conflict", "request_id was already used for a different parameter request.", 409)
                return previous[1]
            owner = self._api.graph_parameter_owner(record.graph)
            # Sibling function graphs share parent parameters and must not compile during mutation.
            for job in self._jobs.values():
                if job.state not in ACTIVE_STATES:
                    continue
                other = self._record(job.graph_id)
                try:
                    other_owner = self._api.graph_parameter_owner(other.graph)
                except GraphParameterError:
                    raise McpBridgeError("graph_busy", "Cannot confirm the owner of an active compile job; wait before changing parameters.", 409)
                if self._api._same_graph(owner, other_owner):
                    raise McpBridgeError("graph_busy", "A function in this Substance graph is compiling; wait before changing parameters.", 409)
            current = self._api.read_graph_parameters(owner)
            if current["parameters_revision"] != expected_parameters_revision:
                raise McpBridgeError("parameters_revision_conflict", "Graph Parameters changed; read them again before retrying.", 409)
            result = {"graph_id": graph_id, "request_id": request_id,
                      **self._api.create_graph_parameter(owner, spec)}
            self._parameter_requests[request_id] = (fingerprint, result)
            return result
        except GraphParameterError as error:
            raise McpBridgeError(error.code, str(error), 400, error.details) from error

    def submit(self, graph_id: str, source: str, expected_revision: str, request_id: str, *, origin: str = "mcp") -> dict[str, Any]:
        if origin not in {"manual", "agent", "mcp"}:
            raise McpBridgeError("invalid_origin", "Unknown compilation origin.")
        if self._closed:
            raise McpBridgeError("service_closed", "Compilation manager has stopped.", 409)
        if not isinstance(source, str) or not source.strip():
            raise McpBridgeError("invalid_source", "source must be a non-empty DSL string.")
        if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
            raise McpBridgeError("source_too_large", "source exceeds the 256 KiB limit.")
        if not isinstance(expected_revision, str) or len(expected_revision) != 64:
            raise McpBridgeError("invalid_revision", "expected_revision must be a SHA-256 revision from graph context.")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 128:
            raise McpBridgeError("invalid_request_id", "request_id must be a non-empty string up to 128 characters.")
        if origin in {"agent", "mcp"}:
            issues = self._sample_annotation_issues(source)
            if issues:
                raise McpBridgeError("source_documentation_missing", "Document every sampled input before submitting generated DSL.", 400, {"issues": issues})
        record = self._record(graph_id)
        with self._lock:
            existing_id = self._request_jobs.get(request_id)
            if existing_id is not None:
                existing = self._jobs[existing_id]
                if existing.graph_id == graph_id and existing.source == source and existing.base_revision == expected_revision:
                    return {"accepted": True, "idempotent": True, "job": self._job_payload(existing, include_source=False)}
                raise McpBridgeError("request_id_conflict", "request_id was already used with different submission data.", 409)
            current = self._source(record.graph)
            actual_revision = source_revision(current)
            if expected_revision != actual_revision:
                raise McpBridgeError("revision_conflict", "The graph source changed; read graph context and retry.", 409, {
                    "expected_revision": expected_revision, "actual_revision": actual_revision,
                })
            if any(job.graph_id == graph_id and job.state in ACTIVE_STATES for job in self._jobs.values()):
                raise McpBridgeError("graph_busy", "A compile job is already running for this graph.", 409)
            if origin == "manual":
                # Preserve the user's current draft before compiling, but only
                # after all admission checks. Agent/MCP candidates stay private
                # until successful lowering.
                self._api.save_graph_source(record.graph, current)
            job = _Job(uuid4().hex, request_id, graph_id, source, expected_revision, time.time())
            job.origin = origin
            self._jobs[job.job_id] = job
            self._request_jobs[request_id] = job.job_id
        worker = threading.Thread(target=self._compile_worker, args=(job.job_id,), name=f"DslMcpCompile-{job.job_id[:8]}", daemon=True)
        try:
            worker.start()
        except Exception as error:
            self._finish_worker_exception(job.job_id, error)
        return {"accepted": True, "idempotent": False, "job": self._job_payload(job, include_source=False)}

    def job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise McpBridgeError("job_not_found", "No DSL MCP job has this job_id.", 404)
            return self._job_payload(job, include_source=True)

    def cancel_job(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise McpBridgeError("job_not_found", "No DSL MCP job has this job_id.", 404)
            if job.state in ACTIVE_STATES:
                job.cancelled = True
                job.state = "cancelled"
            return self._job_payload(job, include_source=False)

    def _compile_worker(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or self._closed or job.cancelled:
                return
            job.state = "compiling"
            source = job.source
        try:
            response = compile_source(source, context={})
        except BaseException as error:
            self._schedule(lambda error=error: self._finish_worker_exception(job_id, error))
            return
        self._schedule(lambda: self._finish_compile(job_id, response))

    def _finish_worker_exception(self, job_id: str, error: BaseException) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.cancelled:
                return
            job.state = "failed"
            job.diagnostics = [{
                "code": "DSL3001", "severity": "Error", "message": f"Compiler worker failed: {error}",
                "suggestion": "Check the native compiler installation and retry.", "line": 1, "column": 1,
            }]
        self._notify(job)

    def _finish_compile(self, job_id: str, response: Any) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None or job.cancelled or self._closed:
                return
            record = self._graphs.get(job.graph_id)
            if record is None:
                job.state = "failed"
                job.diagnostics = [{"code": "graph_unavailable", "severity": "Error", "message": "The target graph is no longer available."}]
                self._notify(job)
                return
            try:
                self._record(job.graph_id)
                identity_matches = self._graph_key(record.graph) == record.graph_key
                revision_matches = source_revision(self._source(record.graph)) == job.base_revision
            except Exception:
                identity_matches = revision_matches = False
            if not identity_matches or not revision_matches:
                job.state = "conflict"
                job.diagnostics = [{"code": "revision_conflict", "severity": "Error", "message": "The target identity or source changed while this job was compiling."}]
                self._notify(job)
                return
            job.diagnostics = list(getattr(response, "diagnostics", ()))
            if not getattr(response, "success", False):
                job.state = "failed"
                self._notify(job)
                return
            job.state = "lowering"
        try:
            node_count = self._api.lower_graph_ir(record.graph, response.graph_ir or {})
            self._api.save_graph_source(record.graph, job.source, last_successful_source=job.source, graph_ir=response.graph_ir or {})
        except BaseException as error:
            with self._lock:
                job.state = "failed"
                job.diagnostics = [{
                    "code": getattr(error, "code", "DSL3001"), "severity": "Error", "message": str(error),
                    "suggestion": getattr(error, "suggestion", "Check the Designer graph and generated node definitions."),
                    "line": 1, "column": 1,
                }]
            self._notify(job)
            return
        with self._lock:
            job.state = "succeeded"
            job.result = {"node_count": node_count, "revision": source_revision(job.source), "graph_ir": response.graph_ir or {}}
        self._notify(job)

    def _notify(self, job: _Job) -> None:
        if self._on_result is not None:
            try:
                graph = self._record(job.graph_id).graph
            except McpBridgeError:
                return  # Keep the terminal result queryable; never route to a changed identity.
            self._on_result(graph, job)

    def _record(self, graph_id: str) -> _GraphRecord:
        if not graph_id:
            raise McpBridgeError("missing_graph_id", "graph_id is required.")
        record = self._graphs.get(graph_id)
        if record is None:
            raise McpBridgeError("graph_not_found", "No function graph has this graph_id.", 404)
        if self._graph_key(record.graph) != record.graph_key:
            raise McpBridgeError("graph_identity_changed", "The target graph identity changed; list graphs again.", 409)
        health_check = getattr(self._api, "graph_health", None)
        if callable(health_check):
            health = health_check(record.graph, record.graph_key)
            if not health["available"]:
                raise McpBridgeError("graph_unavailable", health["reason"], 409)
        return record

    def _source(self, graph: Any) -> str:
        if self._source_for_graph is not None:
            value = self._source_for_graph(graph)
            if isinstance(value, str):
                return value
        return self._api.load_graph_source(graph) or ""

    def _resolve_host(self, record: _GraphRecord) -> str:
        try:
            context_reader = getattr(self._api, "function_graph_host_context", None)
            context = context_reader(record.graph) if callable(context_reader) else None
            if context is not None:
                host = str(context["label"])
            else:
                _pos_available, host = self._api.function_graph_pos_context(record.graph)
        except BaseException as error:
            host = f"unavailable: {error}"
        record.host = host
        return host

    def _graph_summary(self, record: _GraphRecord, active: bool) -> dict[str, Any]:
        graph = record.graph
        available, error = True, None
        try:
            self._record(record.graph_id)
        except Exception as failure:
            available, error = False, str(failure)
        try:
            identifier = str(graph.getIdentifier())
        except BaseException:
            identifier = record.graph_key
        try:
            label = getattr(self._api, "function_graph_host_label", lambda graph: None)(graph)
        except Exception:
            label = None
        package_info = {"path": "", "uid": ""}
        for field, getter in (("path", "getFilePath"), ("uid", "getUID")):
            try:
                package_info[field] = str(getattr(graph.getPackage(), getter)() or "")
            except Exception:
                pass
        return {
            "graph_id": record.graph_id,
            "tab_code": graph_tab_code(record.graph_key),
            "identifier": identifier,
            "graph_type": self._api.graph_type_label(graph),
            "active_in_designer": active,
            "active_in_editor": record.graph_id == self._editor_active_id(),
            "label": label or identifier or "Function graph",
            "package": package_info,
            "available": available,
            "unavailable_reason": error,
            "preview": self._preview_capability(graph),
            "host_path": record.host,
        }

    def _preview_capability(self, graph: Any) -> dict[str, Any]:
        try:
            context = self._api.function_graph_host_context(graph)
        except Exception:
            context = None
        if context is not None and context.get("kind") == "pixel_processor":
            return {"available": True, "mode": "on_demand", "tool": "dsl_get_graph_preview",
                    "sampled_input_connections": "unverified",
                    "note": "Optional visual check in a disposable package copy. Sampling availability does not verify connected image inputs; skip appearance judgments until required connections are confirmed."}
        return {"available": False, "reason": "Automatic image preview currently supports Pixel Processor hosts only."}

    def _is_active(self, record: _GraphRecord) -> bool:
        active = self.observe_current_graph()
        return active is not None and active.graph_id == record.graph_id

    @staticmethod
    def _job_payload(job: _Job, include_source: bool) -> dict[str, Any]:
        result = {
            "origin": job.origin,
            "job_id": job.job_id,
            "request_id": job.request_id,
            "graph_id": job.graph_id,
            "state": job.state,
            "diagnostics": job.diagnostics,
            "result": job.result,
            "created_at": job.created_at,
        }
        if include_source:
            result["source"] = job.source
            result["base_revision"] = job.base_revision
        return result

    def diagnostic_snapshot(self) -> dict[str, Any]:
        """No DSL source, generated IR, access credentials or model messages."""
        graphs = [self._graph_summary(record, False) for record in self._graphs.values()]
        jobs = [{"job_id": job.job_id, "graph_id": job.graph_id, "origin": job.origin,
                 "state": job.state, "created_at": job.created_at,
                 "diagnostics": job.diagnostics} for job in list(self._jobs.values())[-30:]]
        return {"graphs": graphs, "jobs": jobs, "editor_active_graph_id": self._editor_active_id()}
