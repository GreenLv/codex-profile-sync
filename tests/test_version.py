from __future__ import annotations

import tomllib
from pathlib import Path

from codex_profile_sync import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_consistent_across_package_metadata_and_readmes():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == __version__
    for filename in ("README.md", "README.zh-CN.md"):
        readme = (ROOT / filename).read_text(encoding="utf-8")
        assert f"`{__version__}`" in readme
        assert "`0.1.0`" not in readme
