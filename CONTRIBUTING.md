# Contributing

Contributions should preserve the separation between the public engine, private
source bundles, and local Codex runtime state.

Before opening a pull request:

```shell
python -m pip install -e '.[dev]'
pytest
ruff check .
python -m build
python scripts/audit_public_tree.py .
```

Use only synthetic fixtures. Do not commit real Codex profiles, skills, MCP
commands, plugin inventories, credentials, user names, email addresses, local
absolute paths, state files, or captured command output.

New writable surfaces require tests for ownership, conflicts, atomicity,
rollback, symlinks, and path traversal. Network access, Git operations, and
credential handling are outside the project's scope.
