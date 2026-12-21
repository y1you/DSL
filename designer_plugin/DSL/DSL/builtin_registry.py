"""Presentation adapter for compiler-owned DSL language metadata."""

from __future__ import annotations

from dataclasses import dataclass

try:
    from .compiler import language_metadata
except ImportError:
    from compiler import language_metadata


_METADATA = language_metadata() or {}
TYPE_NAMES = tuple(_METADATA.get("types", ()))
KEYWORDS = tuple(_METADATA.get("keywords", ()))
DESIGNER_VARIABLES = tuple(_METADATA.get("designer_variables", (
    "$time", "$pos", "$sizelog2", "$size", "$physicalsize", "$normalformat",
    "$tiling", "$pixelratio", "$uvtile",
)))


@dataclass(frozen=True)
class BuiltinSpec:
    name: str
    signature: str
    return_type: str
    description: str
    designer_definition: str | None = None
    input_properties: tuple[str, ...] = ()
    output_property: str = "unique_filter_output"
    supports_vectors: bool = False
    value_range: str | None = None

    @property
    def help_text(self) -> str:
        return f"{self.signature} -> {self.return_type}\n{self.description}"

    def documentation_fragment(self) -> str:
        lines = [f"### `{self.name}`", "", f"`{self.signature} -> {self.return_type}`", "", self.description]
        if self.designer_definition:
            lines.extend(["", f"Designer node: `sbs::function::{self.designer_definition}`."])
        if self.input_properties:
            lines.extend(["", "Designer inputs: " + ", ".join(f"`{value}`" for value in self.input_properties) + "."])
        if self.value_range:
            lines.extend(["", f"Value range: {self.value_range}."])
        return "\n".join(lines)


def _native_builtins() -> tuple[BuiltinSpec, ...]:
    specs: list[BuiltinSpec] = []
    for item in _METADATA.get("builtin_signatures", ()):
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        signature = item.get("signature")
        return_type = item.get("return_type")
        description = item.get("description")
        if not all(isinstance(value, str) for value in (name, signature, return_type, description)):
            continue
        assert isinstance(name, str)
        assert isinstance(signature, str)
        assert isinstance(return_type, str)
        assert isinstance(description, str)
        input_properties = item.get("input_properties", ())
        designer_definition = item.get("designer_definition")
        output_property = item.get("output_property")
        specs.append(BuiltinSpec(
            name=name,
            signature=signature,
            return_type=return_type,
            description=description,
            designer_definition=designer_definition if isinstance(designer_definition, str) else None,
            input_properties=tuple(value for value in input_properties if isinstance(value, str)) if isinstance(input_properties, list) else (),
            output_property=output_property if isinstance(output_property, str) else "unique_filter_output",
            supports_vectors=bool(item.get("supports_vectors", False)),
            value_range=item.get("value_range") if isinstance(item.get("value_range"), str) else None,
        ))
    return tuple(specs)


BUILTINS = _native_builtins()

BUILTIN_NAMES = tuple(spec.name for spec in BUILTINS)
COMPLETIONS = TYPE_NAMES + KEYWORDS + BUILTIN_NAMES
FUNCTION_HELP = {spec.name: spec.help_text for spec in BUILTINS}
BY_NAME = {spec.name: spec for spec in BUILTINS}


def builtin_definition(name: str) -> str | None:
    """Return the Designer function suffix for a registered builtin."""
    spec = BY_NAME.get(name)
    return spec.designer_definition if spec else None


def builtin_documentation() -> str:
    """Render the public built-in reference from this registry."""
    return "# DSL Built-in Functions\n\n" + "\n\n".join(
        spec.documentation_fragment() for spec in BUILTINS
    ) + "\n"
