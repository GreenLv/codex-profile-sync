from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import tempfile
from pathlib import Path

from .models import SyncPlan
from .state import backup_root


class ApplyError(RuntimeError):
    pass


def _atomic_write(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, mode)
        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink()


def _mutation_actions(plan: SyncPlan, resource: str) -> dict[str, str]:
    return {
        change.path: change.action
        for change in plan.changes
        if change.resource == resource and change.action in {"create", "update", "delete"}
    }


def _safe_target(path: Path, root: Path) -> None:
    try:
        path.relative_to(root)
    except ValueError as exc:
        raise ApplyError(f"target escapes managed root: {path}") from exc
    current = root
    relative = path.relative_to(root)
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            raise ApplyError(f"target parent is a symlink: {current}")
    if path.is_symlink():
        raise ApplyError(f"target is a symlink: {path}")


def apply_plan(plan: SyncPlan) -> Path:
    if plan.conflicts:
        raise ApplyError("refusing to apply a plan with conflicts")
    stamp = dt.datetime.now(dt.UTC).strftime("%Y%m%dT%H%M%S%fZ")
    backup_dir = backup_root(plan.profile_id) / stamp
    backups: dict[Path, Path] = {}
    created: set[Path] = set()

    config_target = plan.codex_home / "config.toml"
    profile_actions = _mutation_actions(plan, "profile")
    skill_actions = _mutation_actions(plan, "skill")
    targets: list[tuple[Path, str]] = []
    if plan.config_text is not None:
        targets.append((config_target, "config/config.toml"))
    for relative, action in profile_actions.items():
        if action != "adopt":
            targets.append((plan.codex_home / relative, f"profiles/{relative}"))
    for relative, action in skill_actions.items():
        if action != "adopt":
            targets.append((plan.skills_home / relative, f"skills/{relative}"))
    targets.append((plan.state_file, "state/state.json"))

    for target, _ in targets:
        root = (
            plan.codex_home
            if target == config_target or target.parent == plan.codex_home
            else plan.skills_home
            if target == plan.skills_home or plan.skills_home in target.parents
            else plan.state_file.parent
        )
        _safe_target(target, root)

    backup_dir.mkdir(parents=True, mode=0o700)
    os.chmod(backup_dir.parent, 0o700)
    os.chmod(backup_dir, 0o700)
    for target, relative_backup in targets:
        if target.exists():
            backup = backup_dir / relative_backup
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup)
            backups[target] = backup
        else:
            created.add(target)

    try:
        if plan.config_text is not None:
            _atomic_write(config_target, plan.config_text.encode("utf-8"), 0o600)

        for relative, source in plan.profile_sources.items():
            if profile_actions.get(relative) not in {"create", "update"}:
                continue
            _atomic_write(plan.codex_home / relative, source.read_bytes(), 0o600)
        for target in plan.profile_deletes:
            if target.exists():
                target.unlink()

        for relative, source in plan.skill_sources.items():
            if skill_actions.get(relative) not in {"create", "update"}:
                continue
            mode = 0o755 if source.stat().st_mode & 0o111 else 0o644
            _atomic_write(plan.skills_home / relative, source.read_bytes(), mode)
        for target in plan.skill_deletes:
            if target.exists():
                target.unlink()

        state = {
            "schema_version": 1,
            "profile_id": plan.profile_id,
            "config": plan.config_state,
            "profiles": plan.profile_state,
            "skills": plan.skill_state,
        }
        payload = (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _atomic_write(plan.state_file, payload, 0o600)
    except Exception as exc:
        for target in reversed([item[0] for item in targets]):
            try:
                if target in backups:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(backups[target], target)
                elif target in created and target.exists():
                    target.unlink()
            except OSError:
                pass
        raise ApplyError(f"apply failed and rollback was attempted: {exc}") from exc
    return backup_dir
