from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import tomlkit

PROFILE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
PROFILE_FILE_RE = re.compile(r"^[A-Za-z0-9_-]+\.config\.toml$")
SUPPORTED_PLATFORMS = {"macos", "windows", "linux"}
PROTECTED_ROOTS = {"projects", "plugin_marketplaces", "desktop", "profiles"}
PROTECTED_EXACT = {"mcp_servers.node_repl"}
WILDCARD_PATHS = {"plugins.*", "mcp_servers.*"}


class BundleError(ValueError):
    pass


@dataclass(frozen=True)
class Bundle:
    root: Path
    profile_id: str
    common_path: Path
    platform_dir: Path
    managed_paths: tuple[str, ...]
    remove_paths: tuple[str, ...]
    profiles_dir: Path
    skills_dir: Path
    skills_enabled: bool


def _relative_path(root: Path, raw: str, label: str) -> Path:
    candidate = PurePosixPath(raw)
    if candidate.is_absolute() or ".." in candidate.parts:
        raise BundleError(f"{label} must be a relative path inside the source bundle")
    path = root.joinpath(*candidate.parts)
    current = root
    for part in candidate.parts:
        current = current / part
        if current.is_symlink():
            raise BundleError(f"{label} may not traverse a symlink: {raw}")
    return path


def _string_list(table: dict[str, Any], key: str) -> tuple[str, ...]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise BundleError(f"config.{key} must be an array of strings")
    if len(set(value)) != len(value):
        raise BundleError(f"config.{key} contains duplicate entries")
    return tuple(value)


def _validate_managed_path(path: str, *, removal: bool = False) -> None:
    if not path or path.startswith(".") or path.endswith(".") or ".." in path:
        raise BundleError(f"invalid managed path: {path!r}")
    if "*" in path and (removal or path not in WILDCARD_PATHS):
        raise BundleError(f"unsupported wildcard path: {path}")
    if path in WILDCARD_PATHS:
        return
    segments = parse_config_path(path)
    if segments[0] in PROTECTED_ROOTS or tuple(segments) == ("mcp_servers", "node_repl"):
        raise BundleError(f"protected Codex config path may not be managed: {path}")


def parse_config_path(path: str) -> list[str]:
    try:
        value: Any = tomllib.loads(f"{path} = 0")
    except tomllib.TOMLDecodeError as exc:
        raise BundleError(f"invalid TOML config path {path!r}: {exc}") from exc
    segments: list[str] = []
    while isinstance(value, dict):
        if len(value) != 1:
            raise BundleError(f"invalid TOML config path: {path!r}")
        key, value = next(iter(value.items()))
        segments.append(key)
    if value != 0 or not segments:
        raise BundleError(f"invalid TOML config path: {path!r}")
    return segments


def load_bundle(root: Path) -> Bundle:
    root = root.expanduser().absolute()
    if root.is_symlink():
        raise BundleError(f"source bundle may not be a symlink: {root}")
    root = root.resolve()
    manifest = root / "sync.toml"
    if not root.is_dir() or not manifest.is_file():
        raise BundleError(f"source bundle must contain sync.toml: {root}")
    if manifest.is_symlink():
        raise BundleError("sync.toml may not be a symlink")
    try:
        data = tomlkit.parse(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise BundleError(f"cannot parse sync.toml: {exc}") from exc

    if data.get("schema_version") != 1:
        raise BundleError("sync.toml schema_version must be 1")
    profile_id = data.get("profile_id")
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id):
        raise BundleError("profile_id must match [A-Za-z0-9][A-Za-z0-9_-]{0,63}")

    config = data.get("config", {})
    if not isinstance(config, dict):
        raise BundleError("sync.toml must contain a [config] table")
    common_path = _relative_path(
        root, str(config.get("common", "config/common.toml")), "config.common"
    )
    platform_dir = _relative_path(
        root, str(config.get("platform_dir", "config/platforms")), "config.platform_dir"
    )
    managed_paths = _string_list(config, "managed_paths")
    remove_paths = _string_list(config, "remove_paths")
    for item in managed_paths:
        _validate_managed_path(item)
    for item in remove_paths:
        _validate_managed_path(item, removal=True)
    overlap = set(managed_paths) & set(remove_paths)
    if overlap:
        raise BundleError(f"paths cannot be both managed and removed: {sorted(overlap)}")

    named = data.get("named_profiles", {})
    skills = data.get("skills", {})
    if not isinstance(named, dict) or not isinstance(skills, dict):
        raise BundleError("named_profiles and skills must be tables")
    profiles_dir = _relative_path(
        root, str(named.get("directory", "profiles")), "named_profiles.directory"
    )
    skills_dir = _relative_path(root, str(skills.get("directory", "skills")), "skills.directory")
    skills_enabled = skills.get("enabled", False)
    if not isinstance(skills_enabled, bool):
        raise BundleError("skills.enabled must be true or false")

    return Bundle(
        root=root,
        profile_id=profile_id,
        common_path=common_path,
        platform_dir=platform_dir,
        managed_paths=managed_paths,
        remove_paths=remove_paths,
        profiles_dir=profiles_dir,
        skills_dir=skills_dir,
        skills_enabled=skills_enabled,
    )


def ensure_safe_tree(root: Path) -> None:
    if not root.exists():
        return
    if root.is_symlink():
        raise BundleError(f"source directory may not be a symlink: {root}")
    for entry in root.rglob("*"):
        if entry.is_symlink():
            raise BundleError(f"source bundle may not contain symlinks: {entry}")
        try:
            entry.relative_to(root)
        except ValueError as exc:
            raise BundleError(f"source entry escapes bundle: {entry}") from exc
