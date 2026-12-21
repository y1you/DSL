"""Support report redaction. Reports deliberately exclude source and chats."""

import re
from typing import Any


def redact(value: Any, secrets: tuple[str, ...] = ()) -> Any:
    if isinstance(value, dict):
        return {str(key): "[REDACTED]" if re.search(r"token|(?:^|[_-])key$|api.?key|authorization|password|secret", str(key), re.I)
                else redact(item, secrets) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    for secret in sorted((item for item in secrets if item), key=len, reverse=True):
        value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"(?i)(Bearer\s+)[^\s\"'<>]+", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)((?:api[_-]?key|token|password|secret|authorization|x-dsl-mcp-token)\s*[:=]\s*)[^\s,;\"'<>]+", r"\1[REDACTED]", value)
    return value
