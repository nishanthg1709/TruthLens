"""Cross-platform binary resolution helpers for FFmpeg and FFprobe."""

from __future__ import annotations

import os
import shutil

DEFAULT_TOOL_FALLBACK_DIRS: tuple[str, ...] = (
    "/usr/bin",
    "/usr/local/bin",
    "/opt/homebrew/bin",
)


def resolve_tool_path(
    binary_name: str,
    fallback_path: str = "/opt/homebrew/bin",
) -> str:
    """Resolve an executable binary path safely across Linux containers and macOS."""
    found = shutil.which(binary_name)
    if found:
        return found

    if os.path.isabs(binary_name):
        if os.path.isfile(binary_name) and os.access(binary_name, os.X_OK):
            return binary_name
        return binary_name

    seen: set[str] = set()
    for directory in (fallback_path, *DEFAULT_TOOL_FALLBACK_DIRS):
        if directory in seen:
            continue
        seen.add(directory)
        candidate = os.path.join(directory, binary_name)
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate

    return binary_name
