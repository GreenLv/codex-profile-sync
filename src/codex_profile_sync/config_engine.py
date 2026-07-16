from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import tomlkit
from tomlkit.items import Item

from .bundle import PROTECTED_ROOTS, Bundle, BundleError, parse_config_path

MISSING = object()


def value_hash(value: Any) -> str:
    normalized = _plain(value)
    payload = json.dumps(
        normalized, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _plain(value: Any) -> Any:
    if isinstance(value, Item):
        return _plain(value.unwrap())
    if isinstance(value, dict):
        return {str(key): _plain(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _load_optional(path: Path) -> Any:
    if not path.exists():
        return tomlkit.document()
    if path.is_symlink():
        raise BundleError(f"configuration source may not be a symlink: {path}")
    try:
        return tomlkit.parse(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BundleError(f"cannot parse TOML source {path}: {exc}") from exc


def load_desired(bundle: Bundle, platform: str) -> Any:
    common = _load_optional(bundle.common_path)
    overlay = _load_optional(bundle.platform_dir / f"{platform}.toml")
    desired = deepcopy(common)
    _deep_overlay(desired, overlay)
    return desired


def _deep_overlay(base: Any, overlay: Any) -> None:
    for key, value in overlay.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_overlay(base[key], value)
        else:
            base[key] = deepcopy(value)


def _segments(path: str) -> list[str]:
    return parse_config_path(path)


def get_path(document: Any, path: str) -> Any:
    current = document
    for segment in _segments(path):
        if not isinstance(current, dict) or segment not in current:
            return MISSING
        current = current[segment]
    return current


def set_path(document: Any, path: str, value: Any) -> None:
    segments = _segments(path)
    current = document
    for segment in segments[:-1]:
        if segment not in current:
            current[segment] = tomlkit.table()
        if not isinstance(current[segment], dict):
            raise BundleError(f"cannot manage {path}: {segment} is not a table in target")
        current = current[segment]
    current[segments[-1]] = deepcopy(value)


def delete_path(document: Any, path: str) -> bool:
    segments = _segments(path)
    current = document
    for segment in segments[:-1]:
        if not isinstance(current, dict) or segment not in current:
            return False
        current = current[segment]
    if not isinstance(current, dict) or segments[-1] not in current:
        return False
    del current[segments[-1]]
    return True


def _validate_protected_desired(desired: Any) -> None:
    for root in PROTECTED_ROOTS:
        if root in desired:
            raise BundleError(f"source config contains protected root table: {root}")
    if get_path(desired, "mcp_servers.node_repl") is not MISSING:
        raise BundleError("source config contains protected path: mcp_servers.node_repl")


def expand_managed_paths(desired: Any, declared: tuple[str, ...]) -> list[str]:
    expanded: list[str] = []
    for path in declared:
        if path.endswith(".*"):
            root = path[:-2]
            table = get_path(desired, root)
            if table is MISSING:
                continue
            if not isinstance(table, dict):
                raise BundleError(f"wildcard managed path requires a table: {path}")
            for key in table:
                if root == "mcp_servers" and key == "node_repl":
                    raise BundleError(
                        "protected Codex config path may not be managed: mcp_servers.node_repl"
                    )
                candidate = f"{root}.{json.dumps(str(key))}"
                expanded.append(candidate)
        else:
            if get_path(desired, path) is MISSING:
                raise BundleError(f"managed path is absent from source config: {path}")
            expanded.append(path)
    return expanded


def merge_config(
    original_text: str,
    desired: Any,
    managed_paths: tuple[str, ...],
    remove_paths: tuple[str, ...],
    previous: dict[str, dict[str, Any]],
) -> tuple[str, dict[str, dict[str, Any]], list[tuple[str, str]], list[tuple[str, str]]]:
    try:
        target = tomlkit.parse(original_text) if original_text.strip() else tomlkit.document()
    except ValueError as exc:
        raise BundleError(f"cannot parse target config.toml: {exc}") from exc
    _validate_protected_desired(desired)
    expanded = expand_managed_paths(desired, managed_paths)
    desired_set = set(expanded)
    owned_prefixes = tuple(path[:-1] for path in managed_paths if path.endswith("*"))
    changes: list[tuple[str, str]] = []
    conflicts: list[tuple[str, str]] = []
    next_state: dict[str, dict[str, Any]] = {}

    for path in expanded:
        wanted = get_path(desired, path)
        current = get_path(target, path)
        wanted_hash = value_hash(wanted)
        if current is MISSING:
            action = "create"
        elif value_hash(current) != wanted_hash:
            action = "update"
        else:
            action = "adopt" if path not in previous else "none"
        if action != "none":
            changes.append((action, path))
        set_path(target, path, wanted)
        next_state[path] = {"hash": wanted_hash}

    stale = {
        path
        for path in previous
        if path not in desired_set and any(path.startswith(prefix) for prefix in owned_prefixes)
    }
    removals = set(remove_paths) | stale
    for path in sorted(removals):
        current = get_path(target, path)
        if current is MISSING:
            continue
        prior = previous.get(path)
        if prior is None:
            conflicts.append((path, "refusing to remove a config value not previously managed"))
            continue
        if value_hash(current) != prior.get("hash"):
            conflicts.append((path, "managed config value was modified locally"))
            continue
        delete_path(target, path)
        changes.append(("delete", path))

    rendered = tomlkit.dumps(target)
    tomlkit.parse(rendered)
    return rendered, next_state, changes, conflicts
