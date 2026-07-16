from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def isolated_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("CODEX_PROFILE_SYNC_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.delenv("CODEX_HOME", raising=False)
    return home


@pytest.fixture
def bundle_factory(tmp_path: Path):
    def make(
        *,
        managed: list[str] | None = None,
        removed: list[str] | None = None,
        skills: bool = False,
        common: str = "",
        platform: str = "",
    ) -> Path:
        root = tmp_path / "bundle"
        (root / "config" / "platforms").mkdir(parents=True)
        (root / "profiles").mkdir()
        (root / "skills").mkdir()
        managed_text = ", ".join(f'"{item}"' for item in (managed or []))
        removed_text = ", ".join(f'"{item}"' for item in (removed or []))
        (root / "sync.toml").write_text(
            f"""schema_version = 1
profile_id = "test-profile"

[config]
common = "config/common.toml"
platform_dir = "config/platforms"
managed_paths = [{managed_text}]
remove_paths = [{removed_text}]

[named_profiles]
directory = "profiles"

[skills]
directory = "skills"
enabled = {str(skills).lower()}
""",
            encoding="utf-8",
        )
        (root / "config" / "common.toml").write_text(common, encoding="utf-8")
        (root / "config" / "platforms" / "linux.toml").write_text(
            platform, encoding="utf-8"
        )
        return root

    return make
