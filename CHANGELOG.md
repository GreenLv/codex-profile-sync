# Changelog

[简体中文](CHANGELOG.zh-CN.md)

Public releases are listed newest first.

## Unreleased

No user-facing changes yet.

## 0.1.1 - 2026-08-07

### Changed

- Normal installation no longer requires a source checkout. Install the published package with `pipx install codex-profile-sync` or `uv tool install codex-profile-sync`.
- Package pages now link directly to the project homepage, documentation, and issue tracker.

### Maintainer changes

- TestPyPI and PyPI publishing use separately approved OIDC workflows, with GitHub Actions pinned to exact commits.
- An automated check keeps the package version and both README editions consistent.

The commands, exit codes, private bundle format, and protected configuration paths did not change in this release.
