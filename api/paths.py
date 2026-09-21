"""Path safety helpers for scan and quarantine restore."""

from __future__ import annotations

from pathlib import Path


def resolve_under_root(path_str: str, scan_root: Path) -> Path:
    """Resolve path and ensure it stays under scan_root. Raises ValueError."""
    if not path_str or not str(path_str).strip():
        raise ValueError("path is required")

    root = scan_root.resolve()
    candidate = Path(path_str)
    if not candidate.is_absolute():
        candidate = root / candidate

    try:
        resolved = candidate.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"path does not exist: {path_str}") from exc

    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path outside scan root: {path_str}") from exc

    return resolved


def resolve_destination_under_root(path_str: str, scan_root: Path) -> Path:
    """Resolve a restore destination; parent must exist and stay under root."""
    if not path_str or not str(path_str).strip():
        raise ValueError("path is required")

    root = scan_root.resolve()
    candidate = Path(path_str)
    if not candidate.is_absolute():
        candidate = root / candidate

    parent = candidate.parent
    try:
        parent_resolved = parent.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"destination parent does not exist: {parent}") from exc

    try:
        parent_resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path outside scan root: {path_str}") from exc

    resolved = (parent_resolved / candidate.name).resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path outside scan root: {path_str}") from exc

    if resolved.exists():
        raise ValueError(f"destination already exists: {resolved}")

    return resolved
