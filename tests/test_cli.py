from __future__ import annotations

import json
from pathlib import Path

from codex_profile_sync.cli import EXIT_CONFLICT, EXIT_DRIFT, main


def test_init_creates_sanitized_bundle(tmp_path: Path):
    destination = tmp_path / "private-profile"
    assert main(["init", str(destination)]) == 0
    assert (destination / "sync.toml").is_file()
    assert (destination / "config" / "platforms" / "windows.toml").is_file()
    assert not (destination / ".git").exists()
    assert not list((destination / "skills").glob("SKILL.md"))
    assert (destination / "skills" / ".gitkeep").is_file()


def test_json_plan_has_stable_top_level_fields(
    bundle_factory, isolated_home: Path, capsys
):
    bundle = bundle_factory(managed=["web_search"], common='web_search = "live"\n')
    code = main(
        [
            "plan",
            "--source",
            str(bundle),
            "--platform",
            "linux",
            "--codex-home",
            str(isolated_home / ".codex"),
            "--json",
        ]
    )
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert {
        "schema_version",
        "platform",
        "changes",
        "conflicts",
        "warnings",
        "target_paths",
    } <= payload.keys()


def test_doctor_returns_drift_then_clean(bundle_factory, isolated_home: Path, capsys):
    bundle = bundle_factory(managed=["web_search"], common='web_search = "live"\n')
    base = [
        "--source",
        str(bundle),
        "--platform",
        "linux",
        "--codex-home",
        str(isolated_home / ".codex"),
    ]
    assert main(["doctor", *base]) == EXIT_DRIFT
    capsys.readouterr()
    assert main(["apply", *base, "--yes"]) == 0
    capsys.readouterr()
    assert main(["doctor", *base]) == 0


def test_apply_conflict_does_not_write(bundle_factory, isolated_home: Path):
    bundle = bundle_factory(skills=True)
    source = bundle / "skills" / "x.txt"
    source.write_text("source", encoding="utf-8")
    target = isolated_home / ".agents" / "skills" / "x.txt"
    target.parent.mkdir(parents=True)
    target.write_text("local", encoding="utf-8")
    code = main(
        [
            "apply",
            "--source",
            str(bundle),
            "--platform",
            "linux",
            "--codex-home",
            str(isolated_home / ".codex"),
            "--yes",
        ]
    )
    assert code == EXIT_CONFLICT
    assert target.read_text() == "local"
    assert not (isolated_home / ".codex" / "config.toml").exists()
