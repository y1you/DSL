"""Graph input parameters using the documented SDResource property API.

See Adobe's installed sample_sbs_graph_inputs.py and test_write_content.py.
Annotation names/types are checked against getPropertyAnnotations at runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any


PARAMETER_TYPES = ("bool", "int", "int2", "int3", "int4",
                   "float", "float2", "float3", "float4", "string")
PARAMETER_FIELDS = ("min", "max", "clamp", "step", "visible_if", "label", "group")
_SDK_SUFFIX = {name: name.capitalize() for name in PARAMETER_TYPES}


def graph_parameter_tools() -> list[dict[str, Any]]:
    string = {"type": "string"}
    return [
        {"name": "dsl_get_graph_parameters",
         "description": "Read the owning Substance graph's Graph Parameters and parameters_revision for the explicitly selected function graph_id. Confirm the returned target before creation.",
         "inputSchema": {"type": "object", "properties": {"graph_id": string}, "required": ["graph_id"], "additionalProperties": False}},
        {"name": "dsl_create_graph_parameter",
         "description": "Create a user Graph Parameter in the function graph's owning Substance graph. Read dsl_get_graph_parameters first; pass parameters_revision as expected_parameters_revision. Set identifier, type, default_value and optional min/max/clamp/step/visible_if/label/group. Existing identifiers are never overwritten. Visible If is a Designer expression. Does not compile DSL or save the package.",
         "inputSchema": {"type": "object", "properties": {
             "graph_id": string, "identifier": string, "type": {"type": "string", "enum": list(PARAMETER_TYPES)},
             "default_value": {"anyOf": [{"type": "boolean"}, {"type": "number"}, {"type": "string"},
                                           {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 4}]},
             "expected_parameters_revision": string, "request_id": string,
             "min": {"type": "number"}, "max": {"type": "number"}, "clamp": {"type": "boolean"},
             "step": {"type": "number"}, "visible_if": string, "label": string, "group": string,
         }, "required": ["graph_id", "identifier", "type", "default_value", "expected_parameters_revision", "request_id"],
             "additionalProperties": False}},
    ]


class GraphParameterError(RuntimeError):
    def __init__(self, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.code, self.details = code, details


def _invalid(message: str) -> None:
    raise GraphParameterError("invalid_parameter", message)


def _scalar(value: Any, kind: str, field: str) -> Any:
    if kind == "bool":
        if type(value) is not bool:
            _invalid(f"{field} must be a boolean.")
    elif kind == "string":
        if not isinstance(value, str) or len(value) > 4096 or "\x00" in value:
            _invalid(f"{field} must be a string of at most 4096 characters without NUL.")
    elif kind == "int":
        if type(value) is not int or not -(2 ** 31) <= value < 2 ** 31:
            _invalid(f"{field} must be a signed 32-bit integer.")
    elif kind == "float":
        if type(value) not in (int, float) or abs(value) > 3.402823466e38 or not math.isfinite(value):
            _invalid(f"{field} must be a finite 32-bit float.")
        value = float(value)
    return value


def typed_value(value: Any, kind: str, field: str) -> Any:
    if kind not in PARAMETER_TYPES:
        raise GraphParameterError("unsupported_parameter_type", f"Unsupported type: {kind}.")
    if kind[-1:] in ("2", "3", "4"):
        width = int(kind[-1])
        if not isinstance(value, (list, tuple)) or len(value) != width:
            _invalid(f"{field} must have exactly {width} components.")
        return [_scalar(component, kind[:-1], field) for component in value]
    return _scalar(value, kind, field)


def parameter_spec(identifier: str, type: str, default_value: Any, **fields: Any) -> dict[str, Any]:
    if not isinstance(identifier, str) or len(identifier) > 128 or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", identifier):
        _invalid("identifier must use letters, digits and underscores, beginning with a letter or underscore (max 128).")
    if type not in PARAMETER_TYPES:
        raise GraphParameterError("unsupported_parameter_type", f"type must be one of {PARAMETER_TYPES}.")
    unknown = set(fields) - set(PARAMETER_FIELDS)
    if unknown:
        _invalid(f"Unknown parameter fields: {sorted(unknown)}.")
    annotations = {name: value for name, value in fields.items() if value is not None}
    default = typed_value(default_value, type, "default_value")
    numeric = type.startswith(("int", "float"))
    for field, value in annotations.items():
        if field in ("min", "max", "step"):
            if not numeric:
                _invalid(f"{field} is only supported for numeric parameters.")
            annotations[field] = _scalar(value, "int" if type.startswith("int") else "float", field)
            if field == "step" and value <= 0:
                _invalid("step must be greater than zero.")
        elif field == "clamp":
            if not numeric:
                _invalid("clamp is only supported for numeric parameters.")
            annotations[field] = _scalar(value, "bool", field)
        else:
            annotations[field] = _scalar(value, "string", field)
    if "min" in annotations and "max" in annotations and annotations["min"] > annotations["max"]:
        _invalid("min must not exceed max.")
    if annotations.get("clamp"):
        components = default if isinstance(default, list) else [default]
        if any(("min" in annotations and value < annotations["min"]) or
               ("max" in annotations and value > annotations["max"]) for value in components):
            _invalid("default_value must be inside min/max when clamp is true.")
    return {"identifier": identifier, "type": type, "default_value": default, **annotations}


class GraphParameters:
    def __init__(self, api: Any) -> None:
        self.api = api

    def _value(self, kind: str, value: Any) -> Any:
        value = typed_value(value, kind, "SDK value")
        if kind[-1:] in ("2", "3", "4"):
            # sdbasetypes is exported as a module by sd.api; vectors are ctypes structures.
            value = getattr(self.api.sdbasetypes, kind)(*value)
        return getattr(self.api, "SDValue" + _SDK_SUFFIX[kind]).sNew(value)

    def _json_value(self, value: Any) -> Any:
        if value is None:
            return None
        kind = value.getType().getId()
        if kind not in PARAMETER_TYPES:
            return {"type": kind, "serialized": self.api.SDValueSerializer.sToString(value)}
        raw = value.get()
        return [raw[index] for index in range(int(kind[-1]))] if kind[-1:] in ("2", "3", "4") else raw

    def read(self, graph: Any) -> dict[str, Any]:
        parameters = []
        for prop in graph.getProperties(self.api.SDPropertyCategory.Input):
            if prop.getId().startswith("$"):
                continue  # Designer base inputs are not user Graph Parameters.
            if prop.getType().getId() not in PARAMETER_TYPES:
                parameters.append({"identifier": prop.getId(), "type": prop.getType().getId(),
                                   "readable": False, "reason": "Not a supported value Graph Parameter."})
                continue  # Image inputs and other opaque properties must not block numeric creation.
            annotations = {item.getId(): item for item in graph.getPropertyAnnotations(prop)}
            values = {name: self._json_value(graph.getPropertyAnnotationValueFromId(prop, name))
                      for name in sorted(annotations)}
            parameters.append({
                "identifier": prop.getId(), "type": prop.getType().getId(),
                "default_value": self._json_value(graph.getPropertyValue(prop)),
                **{name: values.get(name) for name in PARAMETER_FIELDS},
                "annotations": values,
                "annotation_types": {name: item.getType().getId() for name, item in annotations.items()},
            })
        label_property = graph.getPropertyFromId("label", self.api.SDPropertyCategory.Annotation)
        target = {"identifier": graph.getIdentifier(), "url": graph.getUrl(),
                  "label": self._json_value(graph.getPropertyValue(label_property)) if label_property is not None else None}
        body = {"target": target, "parameters": parameters}
        revision = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()
        return {**body, "parameters_revision": revision, "supported_types": list(PARAMETER_TYPES)}

    @staticmethod
    def _equal(actual: Any, expected: Any) -> bool:
        if isinstance(expected, list):
            return isinstance(actual, list) and len(actual) == len(expected) and all(
                GraphParameters._equal(a, b) for a, b in zip(actual, expected))
        if isinstance(expected, float):
            return type(actual) in (int, float) and math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-7)
        return actual == expected and (type(actual) is bool) == (type(expected) is bool)

    def create(self, graph: Any, spec: dict[str, Any]) -> dict[str, Any]:
        identifier = spec["identifier"]
        category = self.api.SDPropertyCategory.Input
        if graph.getPropertyFromId(identifier, category) is not None:
            raise GraphParameterError("parameter_exists", f"Parameter {identifier} already exists; creation does not overwrite it.")
        prop = None
        try:
            prop = graph.newProperty(identifier, getattr(self.api, "SDType" + _SDK_SUFFIX[spec["type"]]).sNew(), category)
            if prop is None:
                raise GraphParameterError("parameter_creation_failed", "Designer did not return the new property.")
            annotations = {item.getId(): item for item in graph.getPropertyAnnotations(prop)}
            for field in PARAMETER_FIELDS:
                if field not in spec:
                    continue
                annotation = annotations.get(field)
                if annotation is None or annotation.isReadOnly():
                    raise GraphParameterError("unsupported_parameter_annotation", f"Designer does not expose writable '{field}' for this type.",
                                              {"available_annotations": sorted(annotations)})
                # Adobe's own test obtains the annotation's real type before constructing SDValue.
                graph.setPropertyAnnotationValueFromId(prop, field, self._value(annotation.getType().getId(), spec[field]))
            graph.setPropertyValue(prop, self._value(spec["type"], spec["default_value"]))
            snapshot = self.read(graph)
            actual = next(item for item in snapshot["parameters"] if item["identifier"] == identifier)
            for field, expected in spec.items():
                if not self._equal(actual[field], expected):
                    raise GraphParameterError("parameter_readback_mismatch", f"Designer did not retain requested {field}.",
                                              {"field": field, "expected": expected, "actual": actual[field]})
            return {**snapshot, "created": actual}
        except Exception as error:
            # Only remove the property created by this call, never an existing parameter.
            try:
                prop = prop if prop is not None else graph.getPropertyFromId(identifier, category)
                if prop is not None:
                    graph.deleteProperty(prop)
                if graph.getPropertyFromId(identifier, category) is not None:
                    raise RuntimeError("Created property still exists.")
            except Exception as rollback_error:
                raise GraphParameterError("parameter_rollback_failed", f"Parameter creation failed and rollback failed: {rollback_error}.",
                                          {"identifier": identifier, "creation_error": str(error)}) from error
            if isinstance(error, GraphParameterError):
                raise
            raise GraphParameterError("parameter_creation_failed", f"Designer parameter API failed: {error}.") from error
