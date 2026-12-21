"""Native DSL formatter bridge."""

from __future__ import annotations

try:
    from .compiler import native_format_source
except ImportError:
    from compiler import native_format_source

def format_source(source: str) -> str:
    """Format source through the required native language service."""
    result = native_format_source(source)
    if result is None:
        raise RuntimeError("The native DSL language service is unavailable.")
    return result
