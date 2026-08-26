# codex-profile-sync

简体中文 | [English](README.md) | [介绍文章](https://blog.csdn.net/LvGreat/article/details/162945653) | [更新日志](CHANGELOG.zh-CN.md)

换到另一台 Mac、Windows PC 或 Linux 机器时，不必重新配置 Codex。`codex-profile-sync` 读取一份私有配置包（source bundle），只应用你明确声明的设置和文件。

同步引擎可以公开，真实配置则保存在单独的私有目录或私有 Git 仓库中。工具不会运行 Git、安装插件、登录 MCP 服务，也不会发起网络请求。

如果你的目标不只是跨机器同步 Codex 配置，而是希望在更多 Agent 平台之间复用 Skill 和配置，可以了解 [`skillferry`](https://github.com/GreenLv/skillferry)。它面向 Codex、Claude Code 和 DeepSeek Harness 提供工作区级的可移植性；只需要同步 Codex profile 时，继续使用本工具即可。

## 可以带到另一台机器的内容

- `$CODEX_HOME/config.toml` 中显式声明的配置键；`CODEX_HOME` 默认是 `$HOME/.codex`。
- `CODEX_HOME` 下的 Codex 命名配置文件（named profile），例如 `review.config.toml`。
- `$HOME/.agents/skills` 下可选的用户 Skill；所有权通过内容哈希进行跟踪。

本工具绝不管理身份验证、OAuth 状态、历史记录、会话、日志、SQLite 数据库、缓存、记忆、插件缓存或任何其他 Codex 运行时状态。完整边界请参阅[威胁模型](docs/THREAT_MODEL.md)。

上述路径遵循当前官方 Codex 文档中的[配置与 profiles](https://learn.chatgpt.com/docs/config-file/config-advanced)和[用户 Skills](https://learn.chatgpt.com/docs/customization/skills)约定。

## 安装

需要 Python 3.11 或更高版本。

```shell
pipx install codex-profile-sync
# 或
uv tool install codex-profile-sync
```

从源码 checkout 安装开发环境：

```shell
python -m pip install -e '.[dev]'
```

## 第一次使用

请在本公开引擎仓库之外创建私有配置包：

```shell
codex-profile-sync init "$HOME/private-codex-profile"
```

该命令只创建文件，不会初始化 Git，也不会配置远端仓库。如果你使用 Git 在多台机器间传递配置包，请确保该 Git 仓库保持私有，并在应用配置前自行更新：

```shell
git -C "$HOME/private-codex-profile" pull --ff-only
codex-profile-sync plan --source "$HOME/private-codex-profile"
codex-profile-sync apply --source "$HOME/private-codex-profile"
```

应用前请先检查计划。`apply` 默认要求交互确认；只有在受控自动化环境中才应使用 `--yes`。

## 配置同步内容

每个配置包都包含 `sync.toml`：

```toml
schema_version = 1
profile_id = "portable-codex"

[config]
common = "config/common.toml"
platform_dir = "config/platforms"
managed_paths = ["model_reasoning_effort", "plugins.*", "mcp_servers.*"]
remove_paths = []

[named_profiles]
directory = "profiles"

[skills]
directory = "skills"
enabled = false
```

可移植的通用值写入 `config/common.toml`。各平台的覆盖配置分别写入 `config/platforms/macos.toml`、`windows.toml` 和 `linux.toml`；当前平台的覆盖配置优先于通用值。

`managed_paths` 是允许列表。精确路径用于管理一个标量或表。仅支持 `plugins.*` 和 `mcp_servers.*` 两种通配形式，它们只会展开为源文件中实际存在的具体条目。未声明的本机配置会被保留，包括注释。

`remove_paths` 是唯一的显式删除接口。只有当某个值此前由该配置包管理，且本机值仍然与记录的哈希一致时，才能将其删除。从 `managed_paths` 中移除条目只会放弃管理权，不会删除本机配置。

项目可信状态、插件 marketplace 路径、桌面运行时设置和 `mcp_servers.node_repl` 等受保护的运行时区域不能被管理。

## 命令

```text
codex-profile-sync init <source-dir>
codex-profile-sync plan --source <dir> [--platform auto|macos|windows|linux]
codex-profile-sync apply --source <dir> [--yes]
codex-profile-sync doctor --source <dir>
```

`plan`、`apply` 和 `doctor` 也支持 `--codex-home` 与 `--json`。

退出码如下：

- `0`：执行成功；对于 `doctor`，表示当前已完全同步。
- `1`：输入无效或发生操作错误。
- `2`：`doctor` 检测到可以安全应用的漂移。
- `3`：存在需要手动解决的冲突。

JSON 计划只公开操作名称和路径，不会输出配置值。

## 冲突、备份与回滚

命名配置文件和 Skill 使用平台应用状态目录中的本地状态文件。已经存在且内容相同的文件可以被接管；内容不同且未登记的文件永远不会被覆盖。文件一旦进入管理范围，只有在其内容仍然与上次记录的哈希一致时才会被更新或删除；本机修改会转为冲突。

源端和目标端的符号链接都会被拒绝。写入采用原子操作，现有文件会备份到两个仓库之外；多文件应用中途失败时，工具会尝试恢复所有已经修改的目标文件。

## 开发

```shell
pytest
ruff check .
python -m build
python scripts/audit_public_tree.py .
```

测试使用临时主目录和状态目录，绝不会访问开发者真实的 Codex 配置。

## 当前状态

`0.1.1` 是 alpha 版本。配置包格式已经版本化，但在 `1.0` 之前，CLI 仍可能增加安全且向后兼容的检查。
