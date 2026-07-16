from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import tomlkit

from .bundle import (
    PROFILE_FILE_RE,
    SUPPORTED_PLATFORMS,
    BundleError,
    ensure_safe_tree,
    load_bundle,
)
from .config_engine import load_desired, merge_config
from .models import Change, Conflict, SyncPlan
from .state import file_record, load_state, state_file


def detect_platform(requested: str) -> str:
    if requested != "auto":
        if requested not in SUPPORTED_PLATFORMS:
            raise BundleError(f"unsupported platform: {requested}")
        return requested
    if sys.platform == "darwin":
        return "macos"
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform.startswith("linux"):
        return "linux"
    raise BundleError(f"cannot map host platform {sys.platform!r}")


def resolve_codex_home(explicit: Path | None) -> Path:
    if explicit is not None:
        candidate = explicit.expanduser().absolute()
    else:
        configured = os.environ.get("CODEX_HOME")
        candidate = (
            Path(configured).expanduser().absolute()
            if configured
            else (Path.home() / ".codex").absolute()
        )
    if candidate.is_symlink():
        raise BundleError(f"CODEX_HOME may not be a symlink: {candidate}")
    return candidate.resolve()


def _target_record(path: Path, *, include_mode: bool = False) -> dict[str, Any] | None:
    if not path.exists():
        return None
    if path.is_symlink() or not path.is_file():
        return {"unsafe": True}
    return file_record(path, include_mode=include_mode)


def _same(record_a: dict[str, Any] | None, record_b: dict[str, Any]) -> bool:
    if not record_a or record_a.get("unsafe"):
        return False
    return all(record_a.get(key) == value for key, value in record_b.items())


def _plan_owned_files(
    *,
    plan: SyncPlan,
    resource: str,
    source_dir: Path,
    target_dir: Path,
    previous: dict[str, dict[str, Any]],
    include_mode: bool,
    profile_names_only: bool = False,
) -> tuple[dict[str, Path], list[Path], dict[str, dict[str, Any]]]:
    sources: dict[str, Path] = {}
    deletes: list[Path] = []
    next_state: dict[str, dict[str, Any]] = {}
    if not source_dir.exists() or not source_dir.is_dir():
        raise BundleError(f"source bundle directory is missing: {source_dir}")
    ensure_safe_tree(source_dir)
    for path in sorted(source_dir.rglob("*")):
        if path.is_dir() or path.name == ".gitkeep":
            continue
        if not path.is_file():
            raise BundleError(f"unsupported source entry: {path}")
        relative = path.relative_to(source_dir).as_posix()
        if profile_names_only:
            if "/" in relative or not PROFILE_FILE_RE.fullmatch(relative):
                raise BundleError(f"invalid named profile filename: {relative}")
            try:
                tomlkit.parse(path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                raise BundleError(f"cannot parse named profile {relative}: {exc}") from exc
        source_record = file_record(path, include_mode=include_mode)
        target = target_dir / relative
        target_record = _target_record(target, include_mode=include_mode)
        prior = previous.get(relative)
        sources[relative] = path
        next_state[relative] = source_record

        if target_record and target_record.get("unsafe"):
            plan.conflicts.append(
                Conflict(
                    resource,
                    relative,
                    str(target),
                    "target is a symlink or non-file entry",
                )
            )
        elif target_record is None:
            plan.changes.append(Change(resource, "create", relative, str(target)))
        elif _same(target_record, source_record):
            if prior is None:
                plan.changes.append(Change(resource, "adopt", relative, str(target)))
        elif prior is None:
            plan.conflicts.append(
                Conflict(
                    resource,
                    relative,
                    str(target),
                    "refusing to overwrite an unregistered file",
                )
            )
        elif not _same(target_record, prior):
            plan.conflicts.append(
                Conflict(resource, relative, str(target), "managed file was modified locally")
            )
        else:
            plan.changes.append(Change(resource, "update", relative, str(target)))

    for relative, prior in sorted(previous.items()):
        if relative in sources:
            continue
        target = target_dir / relative
        target_record = _target_record(target, include_mode=include_mode)
        if target_record is None:
            continue
        if target_record.get("unsafe"):
            plan.conflicts.append(
                Conflict(
                    resource,
                    relative,
                    str(target),
                    "managed target became a symlink or non-file",
                )
            )
        elif not _same(target_record, prior):
            plan.conflicts.append(
                Conflict(
                    resource,
                    relative,
                    str(target),
                    "managed file changed before source deletion",
                )
            )
        else:
            plan.changes.append(Change(resource, "delete", relative, str(target)))
            deletes.append(target)
    return sources, deletes, next_state


def build_plan(
    source: Path,
    *,
    requested_platform: str = "auto",
    codex_home: Path | None = None,
) -> SyncPlan:
    bundle = load_bundle(source)
    platform = detect_platform(requested_platform)
    resolved_home = resolve_codex_home(codex_home)
    raw_skills = (Path.home() / ".agents" / "skills").absolute()
    if raw_skills.is_symlink():
        raise BundleError(f"skills target may not be a symlink: {raw_skills}")
    resolved_skills = raw_skills.resolve()
    state_path = state_file(bundle.profile_id)
    previous = load_state(state_path, bundle.profile_id)
    plan = SyncPlan(
        platform=platform,
        profile_id=bundle.profile_id,
        source=bundle.root,
        codex_home=resolved_home,
        skills_home=resolved_skills,
        state_file=state_path,
    )

    target_config = resolved_home / "config.toml"
    if target_config.is_symlink() or (target_config.exists() and not target_config.is_file()):
        plan.conflicts.append(
            Conflict("config", "config.toml", str(target_config), "target is a symlink or non-file")
        )
        original = ""
    else:
        original = target_config.read_text(encoding="utf-8") if target_config.exists() else ""
    desired = load_desired(bundle, platform)
    rendered, config_state, config_changes, config_conflicts = merge_config(
        original,
        desired,
        bundle.managed_paths,
        bundle.remove_paths,
        previous["config"],
    )
    for action, path in config_changes:
        plan.changes.append(Change("config", action, path, str(target_config)))
    for path, reason in config_conflicts:
        plan.conflicts.append(Conflict("config", path, str(target_config), reason))
    plan.config_text = rendered if rendered != original else None
    plan.config_state = config_state

    profile_sources, profile_deletes, profile_state = _plan_owned_files(
        plan=plan,
        resource="profile",
        source_dir=bundle.profiles_dir,
        target_dir=resolved_home,
        previous=previous["profiles"],
        include_mode=False,
        profile_names_only=True,
    )
    plan.profile_sources = profile_sources
    plan.profile_deletes = profile_deletes
    plan.profile_state = profile_state

    if bundle.skills_enabled:
        skill_sources, skill_deletes, skill_state = _plan_owned_files(
            plan=plan,
            resource="skill",
            source_dir=bundle.skills_dir,
            target_dir=resolved_skills,
            previous=previous["skills"],
            include_mode=True,
        )
        plan.skill_sources = skill_sources
        plan.skill_deletes = skill_deletes
        plan.skill_state = skill_state
    else:
        plan.skill_state = dict(previous["skills"])
        if previous["skills"]:
            plan.warnings.append(
                "skills synchronization is disabled; previously managed skills are left untouched"
            )

    return plan
