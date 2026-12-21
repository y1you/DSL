"""Check the comment prologue required for generated DSL sampler inputs."""

from __future__ import annotations

import re


_HEADER = "// Agent texture slots:"
_INPUT = re.compile(r"// Input (\d+): connect=(.*?); purpose=(.*?); notes=(.*)$")
_PLACEHOLDERS = {
    "", "-", "?", "todo", "tbd", "unknown", "role", "required image",
    "how the sample is used", "range, color space, or assumptions",
    "角色", "所需图像", "用途", "备注", "待定", "未知",
}


def sample_input_annotation_issues(source: str, slots: set[int]) -> list[str]:
    """Validate comments for sampled slots; DSL call parsing belongs to Rust."""
    if not slots:
        return []
    lines = source.splitlines()
    issues: list[str] = []
    if not lines or not lines[0].startswith(_HEADER):
        return ["First line must be // Agent texture slots: N=role for every sampled input."]

    roles: dict[int, str] = {}
    for entry in lines[0][len(_HEADER):].split(","):
        match = re.fullmatch(r"\s*(\d+)\s*=\s*(.*?)\s*", entry)
        if match and match.group(2).casefold() not in _PLACEHOLDERS:
            roles[int(match.group(1))] = match.group(2)

    details: dict[int, tuple[str, str, str]] = {}
    for line in lines[1:]:
        if not line.strip():
            continue
        if not line.startswith("//"):
            break
        match = _INPUT.fullmatch(line)
        if match:
            details[int(match.group(1))] = tuple(part.strip() for part in match.groups()[1:])

    for slot in sorted(slots):
        if slot not in roles:
            issues.append(f"Input {slot}: add N=role to the first-line texture-slot map.")
        fields = details.get(slot)
        if fields is None or any(value.casefold() in _PLACEHOLDERS for value in fields):
            issues.append(
                f"Input {slot}: add a leading // Input {slot}: connect=<required image>; "
                "purpose=<how it is used>; notes=<range, color space, or assumptions> comment."
            )
    return issues
