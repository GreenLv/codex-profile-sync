from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

from . import __version__
from .bundle import BundleError
from .io_ops import ApplyError, apply_plan
from .planner import build_plan

EXIT_ERROR = 1
EXIT_DRIFT = 2
EXIT_CONFLICT = 3


def _add_sync_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--source", type=Path, required=True, help="private source bundle")
    parser.add_argument(
        "--platform", choices=("auto", "macos", "windows", "linux"), default="auto"
    )
    parser.add_argument("--codex-home", type=Path, help="override CODEX_HOME")
    parser.add_argument("--json", action="store_true", dest="as_json")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codex-profile-sync")
    parser.add_argument("--version", action="version", version=__version__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="create an empty private source bundle")
    init_parser.add_argument("source_dir", type=Path)

    plan_parser = subparsers.add_parser("plan", help="show changes without writing")
    _add_sync_arguments(plan_parser)

    apply_parser = subparsers.add_parser("apply", help="apply a validated plan")
    _add_sync_arguments(apply_parser)
    apply_parser.add_argument("--yes", action="store_true", help="skip confirmation")

    doctor_parser = subparsers.add_parser("doctor", help="validate the bundle and detect drift")
    _add_sync_arguments(doctor_parser)
    return parser


def _init_bundle(path: Path) -> None:
    path = path.expanduser().absolute()
    if path.is_symlink():
        raise BundleError(f"destination may not be a symlink: {path}")
    path = path.resolve()
    if path.exists() and any(path.iterdir()):
        raise BundleError(f"destination is not empty: {path}")
    (path / "config" / "platforms").mkdir(parents=True, exist_ok=True)
    (path / "profiles").mkdir(parents=True, exist_ok=True)
    (path / "skills").mkdir(parents=True, exist_ok=True)
    (path / "profiles" / ".gitkeep").write_text("", encoding="utf-8")
    (path / "skills" / ".gitkeep").write_text("", encoding="utf-8")
    (path / "sync.toml").write_text(
        """schema_version = 1
profile_id = "portable-codex"

[config]
common = "config/common.toml"
platform_dir = "config/platforms"
managed_paths = []
remove_paths = []

[named_profiles]
directory = "profiles"

[skills]
directory = "skills"
enabled = false
""",
        encoding="utf-8",
    )
    (path / "config" / "common.toml").write_text(
        "# Add only portable Codex settings that sync.toml explicitly manages.\n",
        encoding="utf-8",
    )
    for platform in ("macos", "windows", "linux"):
        (path / "config" / "platforms" / f"{platform}.toml").write_text(
            f"# Add private {platform} overrides here.\n", encoding="utf-8"
        )
    (path / ".gitignore").write_text(
        """# Never store Codex credentials or runtime state in this bundle.
auth.json
*.sqlite
*.sqlite-shm
*.sqlite-wal
logs/
sessions/
cache/
secrets/
*.secret
*.local.toml
""",
        encoding="utf-8",
    )


def _print_plan(plan, *, as_json: bool, extra: dict | None = None) -> None:
    payload = plan.public_dict()
    if extra:
        payload.update(extra)
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
        return
    print(f"Platform: {plan.platform}")
    print(f"Source: {plan.source}")
    if plan.changes:
        print("Changes:")
        for item in plan.changes:
            print(f"  {item.action:6} {item.resource:7} {item.path}")
    else:
        print("Changes: none")
    if plan.conflicts:
        print("Conflicts:")
        for item in plan.conflicts:
            print(f"  {item.resource:7} {item.path}: {item.reason}")
    for warning in plan.warnings:
        print(f"Warning: {warning}")


def _build_from_args(args):
    return build_plan(
        args.source,
        requested_platform=args.platform,
        codex_home=args.codex_home,
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "init":
            _init_bundle(args.source_dir)
            print(f"Created private source bundle: {args.source_dir.expanduser().resolve()}")
            print("No Git repository or remote was created.")
            return 0

        plan = _build_from_args(args)
        if args.command == "plan":
            _print_plan(plan, as_json=args.as_json)
            return EXIT_CONFLICT if plan.conflicts else 0

        if args.command == "doctor":
            codex = shutil.which("codex")
            codex_info = {"available": bool(codex), "version": None}
            if codex:
                try:
                    result = subprocess.run(
                        [codex, "--version"],
                        capture_output=True,
                        text=True,
                        check=False,
                        timeout=10,
                    )
                    output = (result.stdout or result.stderr).strip().splitlines()
                    codex_info["version"] = output[0] if output else "unknown"
                except (OSError, subprocess.SubprocessError):
                    codex_info["version"] = "unavailable"
            _print_plan(plan, as_json=args.as_json, extra={"codex": codex_info})
            if plan.conflicts:
                return EXIT_CONFLICT
            return EXIT_DRIFT if plan.changes else 0

        if args.command == "apply":
            _print_plan(plan, as_json=args.as_json)
            if plan.conflicts:
                return EXIT_CONFLICT
            if not plan.changes:
                return 0
            if not args.yes:
                try:
                    answer = input("Apply these changes? [y/N] ")
                except EOFError:
                    return EXIT_ERROR
                if answer.strip().lower() not in {"y", "yes"}:
                    print("Aborted.")
                    return EXIT_ERROR
            backup = apply_plan(plan)
            if not args.as_json:
                print(f"Applied successfully. Backups: {backup}")
            return 0
    except (BundleError, ApplyError, OSError, ValueError) as exc:
        if getattr(args, "as_json", False):
            print(json.dumps({"schema_version": 1, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    return EXIT_ERROR
