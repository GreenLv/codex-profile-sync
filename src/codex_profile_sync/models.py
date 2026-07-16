from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

Action = Literal["create", "update", "delete", "adopt"]
Resource = Literal["config", "profile", "skill", "state"]


@dataclass(frozen=True)
class Change:
    resource: Resource
    action: Action
    path: str
    target: str


@dataclass(frozen=True)
class Conflict:
    resource: Resource
    path: str
    target: str
    reason: str


@dataclass
class SyncPlan:
    platform: str
    profile_id: str
    source: Path
    codex_home: Path
    skills_home: Path
    state_file: Path
    changes: list[Change] = field(default_factory=list)
    conflicts: list[Conflict] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    config_text: str | None = None
    config_state: dict[str, dict[str, Any]] = field(default_factory=dict)
    profile_sources: dict[str, Path] = field(default_factory=dict)
    profile_deletes: list[Path] = field(default_factory=list)
    profile_state: dict[str, dict[str, Any]] = field(default_factory=dict)
    skill_sources: dict[str, Path] = field(default_factory=dict)
    skill_deletes: list[Path] = field(default_factory=list)
    skill_state: dict[str, dict[str, Any]] = field(default_factory=dict)

    def public_dict(self) -> dict[str, Any]:
        return {
            "schema_version": 1,
            "platform": self.platform,
            "changes": [asdict(item) for item in self.changes],
            "conflicts": [asdict(item) for item in self.conflicts],
            "warnings": list(self.warnings),
            "target_paths": {
                "codex_home": str(self.codex_home),
                "config": str(self.codex_home / "config.toml"),
                "profiles": str(self.codex_home),
                "skills": str(self.skills_home),
                "state": str(self.state_file),
            },
        }
