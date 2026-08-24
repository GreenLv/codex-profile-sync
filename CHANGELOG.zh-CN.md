# 更新日志

[English](CHANGELOG.md)

这里按时间倒序记录公开版本。

## 未发布

暂无面向用户的变化。

## 0.1.1 - 2026-08-07

### 变化

- 日常安装不再需要下载源码。可以直接运行 `pipx install codex-profile-sync` 或 `uv tool install codex-profile-sync` 安装已经发布的软件包。
- 软件包页面现在会直接链接项目主页、使用文档和问题反馈页面。

### 维护与发布

- TestPyPI 和 PyPI 使用分别审批的 OIDC 发布流程，GitHub Actions 固定到精确提交。
- 自动检查会核对软件包版本与中英文 README 中的版本信息。

本版本没有改变命令、退出码、私有配置包格式或受保护的配置路径。
