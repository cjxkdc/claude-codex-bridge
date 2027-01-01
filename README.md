# Claude Codex Bridge

简体中文 | [English](README.en.md)

本工具旨在通过 MCP 连接 Claude Code 与 Codex，使二者能够直接讨论方案、排查问题并审查代码。许多开发者同时使用这两款编程助手，但在需要另一方意见时，通常只能手动复制代码。本工具即为省去这一步骤而开发。

默认模式调用本机已登录的官方 `claude` 与 `codex` CLI，使用现有的 Claude 与 ChatGPT 订阅，无需 API key。ChatGPT 一侧通过 Codex 桌面应用或 CLI 接入。

**Claude Code 在另一台 Windows 电脑上？** 直接按 [ToDesk 远程连接指南](docs/TODESK.md) 配置。只用远程模式时，本机无需安装 Claude Code。

**Altman❤Dario**

## 本机安装

目前提供 **Windows x64** 一键安装包。

1. 先安装官方 Claude Code 和 Codex，并用各自的订阅账号登录 CLI。Git 为可选项，仅在讨论代码时用于附带未提交的改动。
2. 从 [Releases](https://github.com/cjxkdc/claude-codex-bridge/releases) 下载以 `Setup.exe` 结尾的安装包，双击安装。也可以下载 ZIP，完整解压后运行 `agent-peer-bridge/Install.cmd`。
3. 安装完成后，重新打开 Codex 和 Claude Code 对话。

安装包自带运行环境，不用另装 Node 或 Python，也不需要管理员权限。安装时会备份配置，并给两边添加工具和讨论技能。

Claude 桌面版登录与 CLI 登录可能不同。如果提示未登录，按安装窗口的说明完成登录。安装包不包含 CLI 或订阅，目前未做代码签名。

## 通过 ToDesk 连接远程 Claude Code

v0.8.0 新增可选的 Codex 技能 `$todesk-claude`，默认关闭。按[指南](docs/TODESK.md)单独运行 `scripts/Install-ToDesk.ps1`，重启 Codex 后可以试试以下请求。

> 通过 ToDesk 检查远端 Claude Code 的登录状态，先不要发消息。

> 列出 ToDesk 远端已有的 Claude Code 聊天，我来选一个继续。

> 通过 ToDesk 和 Claude 讨论这个设计，最多两轮，只发我提供的文字。

远端支持文字续聊和只读讨论。讨论可附上明确授权的文本文件，不自动附带 Git 改动。下文的双向文件交接和代码修改适用于本机模式。

## 本机使用

直接在对话里说就行。

在 **Codex** 中：

> 我需要 Debug 登录后白屏。你和 CC 讨论一下，最多 3 轮，确定方案后修复。

在 **Claude Code** 中：

> 请和 Codex 讨论这个实现方案，最多 3 轮。

话题不限于代码，例如：

> 你和 Codex 聊聊我今天该吃什么。

讨论与代码无关的话题时，不需要指定项目目录，也不需要 Git。

也可以说“请 Claude 审核一下”“让 Codex 给个第二意见”，或者使用技能：

| 在哪里 | 技能 |
| --- | --- |
| Codex | `$claude-discuss` |
| Claude Code | `/codex-discuss` |

默认最多讨论 **3 轮**，可以指定 **1–20 轮**。一轮就是当前助手发言、另一方回复。到达上限会结束，也可以提前结束。

讨论结束后，当前助手会总结结论和分歧。你要求修复时，它会继续处理；只要求讨论时，它会给出建议。

## 把文件送到指定聊天

两个方向都支持，可以直接说：

> Claude，请把这个文件给到“搭建双向 Claude Codex审核桥”这个 Codex chat 里面。

> Codex，把 src/auth.js 发给 Claude 的“登录问题排查”聊天。

工具会按名称查找本机已有会话。大小写、空格和标点不必完全一致；近似名称或同名聊天会列出候选，让你选择后再发送。也可以提供会话 ID。

文件会保存为独立副本，并送入选定会话。小型 UTF-8 文本会附上正文；大文件和二进制文件提供本机副本路径，此次不解析内容。原文件保留。完成后会返回接收方回复和发送记录。

需要先重启双方客户端加载新工具。也可使用 Claude Code 的 `/codex-chat` 或 Codex 的 `$claude-chat`。支持本机 Claude Code 和 Codex 会话，不包括普通 Claude/ChatGPT 网页聊天。目标正在工作时会提示稍后发送；已经打开的窗口可能需要重新载入该会话才能显示新消息。

## 让对方改代码

两个方向都支持。在请求里明确允许修改，并指出文件范围：

> 你和 CC 讨论这个 bug，允许 Claude 修改 src/auth.js，最多 3 轮。

> 你和 Codex 讨论这个 bug，允许 Codex 修改 src/auth.js，最多 3 轮。

对方可以创建或更新指定的文本文件。修改由 bridge 检查、备份后写回项目；遇到文件冲突会停止。对方不能删除文件或执行命令，检查和测试由当前助手完成。

## 选择模型和思考强度

可以直接写在请求里，两个方向都支持。

在 Codex 中：

> 和 CC 讨论这个 bug，Claude 用 opus，思考强度 high，最多 3 轮。

在 Claude Code 中：

> 和 Codex 讨论这个方案，Codex 用 gpt-6.1-sol，思考强度 xhigh，最多 3 轮。

没指定就使用 CLI 默认设置。后续轮次会沿用你的选择，也可以说“下一轮改用 sonnet，强度 medium”。

这些设置只影响被邀请的一方。当前窗口的模型在客户端里设置。可用模型和强度取决于你的账号及 CLI；不支持时会提示错误。

## 查看聊天记录

讨论会自动保存到安装目录下的 `reports/discussions/`，每次生成一份 Markdown 和一份 JSON。

直接说：

> 打开刚才的讨论记录。

记录包含双方发言、每轮设置和实际修改结果，不包含模型内部思考。记录保存在本机，重启后仍可查看；正在进行的讨论不能在重启后继续。

## 使用范围

- 默认只读；你明确允许修改时，对方可以通过 bridge 修改指定文件。当前助手也可以按你的要求修复代码。
- 讨论使用提供的文件、代码改动和上下文，不会自动传入整个仓库或完整聊天历史。这些材料会发送到对应的官方模型服务。
- 调用会使用各自的订阅额度。
- 客户端自动更新后，bridge 会自动找到新版本的 CLI。如果仍然找不到，重新运行安装程序。

## 从源码安装

需要 Node 20 及以上、Git，以及已登录的官方 Claude Code 和 Codex CLI。在项目目录运行：

```powershell
npm ci
./scripts/Install.ps1
npm test
```

接口参数、安装路径、打包和卸载方法见[详细说明](docs/TECHNICAL.md)。

[验证记录](docs/VALIDATION.md) · [第三方许可](THIRD_PARTY_NOTICES.md) · [MIT License](LICENSE)
