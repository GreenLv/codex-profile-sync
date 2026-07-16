from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any

from platformdirs import user_state_path

STATE_SCHEMA = 1


def state_root() -> Path:
    override = os.environ.get("CODEX_PROFILE_SYNC_STATE_DIR")
    if override:
        return Path(override).expanduser().resolve()
    return user_state_path("codex-profile-sync", appauthor=False)


def state_file(profile_id: str) -> Path:
    return state_root() / "profiles" / f"{profile_id}.json"


def backup_root(profile_id: str) -> Path:
    return state_root() / "backups" / profile_id


def empty_state(profile_id: str) -> dict[str, Any]:
    return {
        "schema_version": STATE_SCHEMA,
        "profile_id": profile_id,
        "config": {},
        "profiles": {},
        "skills": {},
    }


def load_state(path: Path, profile_id: str) -> dict[str, Any]:
    if not path.exists():
        return empty_state(profile_id)
    if path.is_symlink():
        raise ValueError(f"state file may not be a symlink: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read sync state {path}: {exc}") from exc
    if data.get("schema_version") != STATE_SCHEMA or data.get("profile_id") != profile_id:
        raise ValueError(f"state file does not match profile {profile_id}: {path}")
    for key in ("config", "profiles", "skills"):
        if not isinstance(data.get(key), dict):
            raise ValueError(f"state field {key} must be an object")
    return data


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def bytes_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def executable(path: Path) -> bool:
    return bool(stat.S_IMODE(path.stat().st_mode) & 0o111)


def file_record(path: Path, *, include_mode: bool = False) -> dict[str, Any]:
    record: dict[str, Any] = {"hash": file_hash(path)}
    if include_mode:
        record["executable"] = executable(path)
    return record
