# Threat model

## Assets and trust boundaries

`codex-profile-sync` separates three layers:

1. The public engine contains code, documentation, tests, and empty examples.
2. A private source bundle contains the user's selected portable settings and
   optional skills.
3. Local Codex state contains credentials, history, runtime data, caches, and
   machine-generated configuration.

The user trusts the public engine and their private source bundle. Content
already present in target directories is not assumed to be owned by this tool.

## Protected assets

The engine only opens the selected source bundle, the base user `config.toml`,
valid named `*.config.toml` profiles, its own state and backup directories, and
the user skills directory when explicitly enabled.

It does not read, copy, merge, or inventory:

- authentication files, access tokens, API keys, OAuth storage, or keyrings;
- history, sessions, archived sessions, logs, databases, or shell snapshots;
- caches, standalone packages, memories, plugin caches, or desktop state;
- project-local `.codex/config.toml` or administrator-managed configuration.

The tool does not perform network operations or manage Git credentials.

## Write safety

- Base configuration uses an explicit allowlist and preserves undeclared data.
- Runtime-owned configuration paths are rejected even if listed by a bundle.
- Named profiles and skills use last-applied hashes to distinguish managed files
  from unrelated local files.
- Conflicts are collected before any write and block the entire apply.
- Symlinks and paths that escape a declared root are rejected.
- Existing files are backed up and writes use same-directory atomic replacement.
- State is written only after configuration and file operations succeed.
- On an I/O failure, the engine attempts to restore all backed-up targets and
  remove files created by that apply.

## Residual risks

- A private bundle can contain sensitive configuration. Keep it private, use
  environment-variable names instead of literal secrets, and review Git changes
  before pushing it anywhere.
- A user with write access to the source bundle can intentionally request
  changes to non-protected configuration.
- Backups may contain private configuration. They remain local and should be
  protected by normal user-account access controls.
- Hash-based conflict detection protects against accidental overwrites; it is
  not a defense against an attacker who already controls the user's account.
- Codex configuration contracts may evolve. Review official documentation and
  upgrade the engine before relying on newly introduced runtime-owned fields.
