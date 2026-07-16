from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
import tomlkit

from codex_profile_sync.bundle import BundleError
from codex_profile_sync.io_ops import ApplyError, apply_plan
from codex_profile_sync.planner import build_plan


def test_apply_is_idempotent_and_preserves_unmanaged_content(
    bundle_factory, isolated_home: Path
):
    bundle = bundle_factory(
        managed=["web_search"],
        skills=True,
        common='web_search = "live"\n',
    )
    codex_home = isolated_home / ".codex"
    codex_home.mkdir()
    (codex_home / "config.toml").write_text(
        '# local comment\nunmanaged = "keep"\n', encoding="utf-8"
    )
    (bundle / "profiles" / "review.config.toml").write_text(
        'model_reasoning_effort = "high"\n', encoding="utf-8"
    )
    skill = bundle / "skills" / "example" / "tool.sh"
    skill.parent.mkdir()
    skill.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    skill.chmod(0o755)

    first = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert not first.conflicts
    assert {item.resource for item in first.changes} == {"config", "profile", "skill"}
    apply_plan(first)

    config = (codex_home / "config.toml").read_text()
    parsed = tomlkit.parse(config)
    assert parsed["web_search"] == "live"
    assert parsed["unmanaged"] == "keep"
    assert "# local comment" in config
    assert (codex_home / "review.config.toml").is_file()
    installed = isolated_home / ".agents" / "skills" / "example" / "tool.sh"
    assert installed.is_file()
    if os.name != "nt":
        assert installed.stat().st_mode & 0o111

    second = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert not second.changes
    assert not second.conflicts


def test_unregistered_skill_is_never_overwritten(bundle_factory, isolated_home: Path):
    bundle = bundle_factory(skills=True)
    source = bundle / "skills" / "shared" / "data.txt"
    source.parent.mkdir()
    source.write_text("source", encoding="utf-8")
    target = isolated_home / ".agents" / "skills" / "shared" / "data.txt"
    target.parent.mkdir(parents=True)
    target.write_text("local", encoding="utf-8")
    plan = build_plan(bundle, requested_platform="linux", codex_home=isolated_home / ".codex")
    assert len(plan.conflicts) == 1
    assert "unregistered" in plan.conflicts[0].reason
    assert target.read_text() == "local"


def test_modified_managed_skill_blocks_update_and_delete(bundle_factory, isolated_home: Path):
    bundle = bundle_factory(skills=True)
    source = bundle / "skills" / "one" / "data.txt"
    source.parent.mkdir()
    source.write_text("v1", encoding="utf-8")
    codex_home = isolated_home / ".codex"
    plan = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    apply_plan(plan)
    target = isolated_home / ".agents" / "skills" / "one" / "data.txt"
    target.write_text("local edit", encoding="utf-8")

    source.write_text("v2", encoding="utf-8")
    update = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert "modified locally" in update.conflicts[0].reason
    source.unlink()
    deletion = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert "source deletion" in deletion.conflicts[0].reason
    assert target.read_text() == "local edit"


def test_named_profile_adopts_identical_but_rejects_different(
    bundle_factory, isolated_home: Path
):
    bundle = bundle_factory()
    codex_home = isolated_home / ".codex"
    codex_home.mkdir()
    source = bundle / "profiles" / "ci.config.toml"
    source.write_text('sandbox_mode = "read-only"\n', encoding="utf-8")
    target = codex_home / "ci.config.toml"
    target.write_bytes(source.read_bytes())
    adopted = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert any(item.action == "adopt" for item in adopted.changes)
    apply_plan(adopted)
    target.write_text('sandbox_mode = "workspace-write"\n', encoding="utf-8")
    conflict = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert "modified locally" in conflict.conflicts[0].reason


def test_symlink_in_source_is_rejected(bundle_factory, isolated_home: Path, tmp_path: Path):
    bundle = bundle_factory(skills=True)
    external = tmp_path / "external"
    external.write_text("private", encoding="utf-8")
    os.symlink(external, bundle / "skills" / "link")
    with pytest.raises(BundleError, match="symlink"):
        build_plan(bundle, requested_platform="linux", codex_home=isolated_home / ".codex")


def test_source_root_symlink_is_rejected(bundle_factory, isolated_home: Path, tmp_path: Path):
    bundle = bundle_factory()
    linked = tmp_path / "linked-bundle"
    os.symlink(bundle, linked)
    with pytest.raises(BundleError, match="source bundle may not be a symlink"):
        build_plan(linked, requested_platform="linux", codex_home=isolated_home / ".codex")


def test_missing_profiles_directory_is_not_treated_as_delete_all(
    bundle_factory, isolated_home: Path
):
    bundle = bundle_factory()
    (bundle / "profiles").rmdir()
    with pytest.raises(BundleError, match="directory is missing"):
        build_plan(bundle, requested_platform="linux", codex_home=isolated_home / ".codex")


def test_public_example_bundle_is_valid(isolated_home: Path):
    example = Path(__file__).resolve().parents[1] / "examples" / "source-bundle"
    plan = build_plan(example, requested_platform="linux", codex_home=isolated_home / ".codex")
    assert not plan.conflicts
    assert not plan.changes


def test_plan_data_contains_no_config_values(bundle_factory, isolated_home: Path):
    bundle = bundle_factory(
        managed=["mcp_servers.*"],
        common='[mcp_servers.example]\ncommand = "secret-command-value"\n',
    )
    plan = build_plan(bundle, requested_platform="linux", codex_home=isolated_home / ".codex")
    payload = json.dumps(plan.public_dict())
    assert "secret-command-value" not in payload
    assert 'mcp_servers.\\"example\\"' in payload


def test_previously_managed_config_can_be_explicitly_removed(
    bundle_factory, isolated_home: Path
):
    bundle = bundle_factory(managed=["web_search"], common='web_search = "live"\n')
    codex_home = isolated_home / ".codex"
    apply_plan(build_plan(bundle, requested_platform="linux", codex_home=codex_home))

    manifest = bundle / "sync.toml"
    manifest.write_text(
        manifest.read_text()
        .replace('managed_paths = ["web_search"]', "managed_paths = []")
        .replace("remove_paths = []", 'remove_paths = ["web_search"]'),
        encoding="utf-8",
    )
    (bundle / "config" / "common.toml").write_text("", encoding="utf-8")
    deletion = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert any(item.action == "delete" and item.path == "web_search" for item in deletion.changes)
    apply_plan(deletion)
    assert "web_search" not in tomlkit.parse((codex_home / "config.toml").read_text())


def test_lost_state_prevents_overwrite(bundle_factory, isolated_home: Path):
    bundle = bundle_factory(skills=True)
    source = bundle / "skills" / "data.txt"
    source.write_text("v1", encoding="utf-8")
    codex_home = isolated_home / ".codex"
    initial = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    apply_plan(initial)
    initial.state_file.unlink()
    source.write_text("v2", encoding="utf-8")
    plan = build_plan(bundle, requested_platform="linux", codex_home=codex_home)
    assert "unregistered" in plan.conflicts[0].reason


def test_invalid_nested_profile_name_is_rejected(bundle_factory, isolated_home: Path):
    bundle = bundle_factory()
    nested = bundle / "profiles" / "nested"
    nested.mkdir()
    (nested / "review.config.toml").write_text("", encoding="utf-8")
    with pytest.raises(BundleError, match="filename"):
        build_plan(bundle, requested_platform="linux", codex_home=isolated_home / ".codex")


def test_failed_multifile_apply_restores_every_target(
    bundle_factory, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
):
    bundle = bundle_factory(managed=["web_search"], common='web_search = "live"\n')
    (bundle / "profiles" / "ci.config.toml").write_text(
        'sandbox_mode = "read-only"\n', encoding="utf-8"
    )
    codex_home = isolated_home / ".codex"
    codex_home.mkdir()
    config = codex_home / "config.toml"
    original = '# original\nunmanaged = "keep"\n'
    config.write_text(original, encoding="utf-8")
    plan = build_plan(bundle, requested_platform="linux", codex_home=codex_home)

    import codex_profile_sync.io_ops as io_ops

    real_write = io_ops._atomic_write
    calls = 0

    def fail_second_write(path, data, mode):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError("synthetic failure")
        real_write(path, data, mode)

    monkeypatch.setattr(io_ops, "_atomic_write", fail_second_write)
    with pytest.raises(ApplyError, match="rollback"):
        apply_plan(plan)
    assert config.read_text() == original
    assert not (codex_home / "ci.config.toml").exists()
    assert not plan.state_file.exists()
