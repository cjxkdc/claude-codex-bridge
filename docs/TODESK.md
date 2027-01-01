# 通过 ToDesk 使用远程 Claude Code

简体中文 · [English](#english) · [返回首页](../README.md)

在本机 Codex 中，用 `$todesk-claude` 连接自己已授权的另一台 Windows 电脑。可续聊已有的 Claude Code 会话，也可单独发起只读讨论。此功能默认关闭。只需远程模式时，直接使用发行版 ZIP，无需在本机安装 Claude Code 或运行 `Install.cmd`。

## 准备两台电脑

| 位置 | 要求 |
| --- | --- |
| 本机 | Windows x64，已登录的 Codex 和 ToDesk，`todesk-cli.exe`，CPython 3.12 x64 和 pip。发行版包含 Node。 |
| 远端 | 已登录 ToDesk 并授权本机使用终端，进入后出现标准 PowerShell 提示符。可运行 `py -3.12`，官方 `%USERPROFILE%\.local\bin\claude.exe` 已用 Claude 订阅登录。 |

在远端运行 `hostname`，记下返回的主机名。另从 ToDesk 确认远端设备号。登录、设备授权和二次验证都在官方客户端完成。不要把密码、令牌或配置文件发给助手。

## 安装与检查

1. 从 [Releases](https://github.com/cjxkdc/claude-codex-bridge/releases) 下载 Windows x64 ZIP，完整解压到固定、可信的目录。在解压后的 `agent-peer-bridge` 目录打开 PowerShell。已安装本机版的用户也可以在 `%LOCALAPPDATA%\AgentPeerBridge\versions\0.8.0` 中执行。若使用源码，需 Node.js 20 或以上版本，先在仓库根目录运行 `npm ci`。
2. 执行以下命令。在提示中输入 6–16 位纯数字设备号和远端主机名。这样命令历史只包含变量名。

```powershell
$device = Read-Host 'Remote ToDesk device ID'
$targetHost = Read-Host 'Remote hostname'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-ToDesk.ps1 -DeviceId $device -ExpectedHost $targetHost
```

3. 重启 Codex，打开新对话，说“用 ToDesk 检查远端 Claude Code 登录状态，先不要发消息”。`todesk_claude_check` 会连接目标并核对主机名和订阅登录，无需向模型提问。

安装只配置本机。脚本将设备号、主机名和程序路径写入 `.local/todesk.json`，用 pip 核对文件哈希并将 pywinpty 3.1.2 安装到 `.local/todesk-python/`，并注册 `todesk-claude` MCP 和同名技能。安装后请保留整个安装目录，勿分享 `.local/` 或打包整个已配置的目录。

| 可选参数 | 用途 |
| --- | --- |
| `-CliPath`、`-CodexPath`、`-PythonPath`、`-PowerShellPath`、`-NodePath` | 自动查找失败时，指定对应本机程序的完整路径。`-CliPath` 指向 `todesk-cli.exe`。 |
| `-WheelDirectory` | 指向包含 `pywinpty-3.1.2-cp312-cp312-win_amd64.whl` 的本机目录，供离线安装。 |
| `-SkipRegister` | 仅写入依赖和设备配置，跳过 MCP 与技能注册。 |
| `-ReplaceExisting` | 默认保护同名的其他配置。确认要迁移旧版私有桥时才使用，备份并替换同名 MCP 配置和技能的 `SKILL.md`、`agents/openai.yaml`，保留其他文件。 |

## 续聊或讨论

**已有聊天**使用 `todesk_claude_chat`。首次设置时先说“请初始化 ToDesk 固定聊天，列出远端 Claude Code 会话，等我选择”。已有绑定的用户直接查状态。切换只改变选中的会话，不会发送消息。

| 想做的事 | 操作 |
| --- | --- |
| 首次初始化、检查当前目标 | `init` 为固定聊天保留 ID。`status` 返回当前完整 `session_id`。首次发送前 `reserved` 正常。 |
| 选择已有聊天 | `list` 每页最多 60 条，可设 `offset`。`inspect` 用完整 ID 核对标题、项目和忙闲。本人选定后，`bind` 带该 ID 与 `confirmed: true`，返回 `bound`。 |
| 发一条文字 | 先核对 `status` 为 `ready` 或首次 `reserved`。`send` 需当前完整 `session_id`、新的 `request_id`（可用 UUID）和 `message`，最多 20,000 字符，不接受附件。仅当 `received` 且会话、请求 ID 和回复均核对成功，才算收到回复。 |
| 查看回执 | `history` 只返回所选聊天通过桥收发的记录，默认最近 3 轮，可按 `request_id` 查询。 |

例如，选择后说“向刚才选定的 ToDesk 聊天发送一句‘上次提到的两个方案，哪个更容易验证？’”。续聊会恢复远端原项目中的原生上下文。目标仍在工作、原项目不可用或状态为 `missing` 时，先核实远端状态，不另开会话替代。

**临时讨论**使用 `todesk_claude_discuss`，不改变聊天绑定。例如“通过 ToDesk 和 Claude 讨论缓存失效的原因，最多两轮，只分享这段报错”。`start` 需 `objective`、`host_message`，默认 3 轮，可设 `max_rounds` 为 1–20。`continue` 使用同一讨论 ID 和新发言，`status` 查看记录，`finish` 提前结束。服务重启或空闲一小时后，活动讨论过期。

讨论不自动传 Git 改动。仅在明确允许时提供本机绝对目录 `cwd` 和相对路径 `files`。每轮默认重新读取初始文件和沿用初始上下文。某一轮无需再传时，显式传 `files: []` 和 `context: ""`。分享前请从文件和上下文中移除敏感内容。远端 Claude 无文件编辑或命令工具，连接失败时不会改用本机 Claude。

## 记录、故障和卸载

### 数据位置

每次远程请求都使用独立的临时终端，在确认目标主机名后运行安装包中的 Python 脚本。远端 Claude CLI 会向官方模型服务提交提问和相应上下文，消耗其订阅额度。聊天列表会返回标题、路径和会话 ID。远端 `%LOCALAPPDATA%\ToDeskClaude\fixed` 保存绑定与明文收发记录，原生聊天仍由远端 Claude 管理。本机 `%LOCALAPPDATA%\ToDeskClaude\discussions` 保存讨论的 Markdown 和 JSON 记录。

### 连接失败

检查两端登录、终端授权、目标在线状态、主机名、远端标准 PowerShell 提示符及 `py -3.12`。主机名不符就停止，先独立核对设备。若提示终端退出未确认，在 ToDesk 中核对返回的临时终端名。

### 断线或超时

切勿自动重发。依次查 `status` 和 `history`，并在远端核实。若卡在 `pending`，只有本人明确同意将该轮记为未确认后，才用 `acknowledge`，传当前完整 `session_id`、原 `request_id` 和 `confirmed: true`。这只标记 `unconfirmed`，不会补发或撤销消息。

### 升级与卸载

换到新版本目录后，重新运行可选安装脚本并重启 Codex。停用时运行 `codex mcp remove todesk-claude`，再移除 Codex 技能目录里本项目安装的 `todesk-claude` 文件，保留自有文件或按需恢复备份。确认不再使用后可清理 `.local/todesk.json` 与 `.local/todesk-python/`。注销 MCP 不会删除两台机器的记录。

## English

[Back to README](../README.en.md)

Use `$todesk-claude` in Codex to resume a Claude Code chat on another authorized Windows PC or start a separate read-only discussion. This integration is off by default. For remote-only use, choose the release ZIP. You can skip local Claude Code and `Install.cmd`.

### Set up both computers

| Computer | Requirements |
| --- | --- |
| Local | Windows x64, signed-in Codex and ToDesk, `todesk-cli.exe`, CPython 3.12 x64 and pip. The release includes Node. |
| Remote | Signed-in ToDesk with terminal access already authorized for the local computer, a standard PowerShell prompt, working `py -3.12` and the official `%USERPROFILE%\.local\bin\claude.exe` signed in with a Claude subscription. |

Run `hostname` on the remote computer and verify its device ID in ToDesk. Complete login, authorization and any second-factor checks in the official clients. Keep credentials, tokens and configuration files out of prompts.

1. Extract the entire Windows x64 ZIP from [Releases](https://github.com/cjxkdc/claude-codex-bridge/releases) to a trusted, permanent location. Open PowerShell in `agent-peer-bridge`. Existing local installations can use `%LOCALAPPDATA%\AgentPeerBridge\versions\0.8.0`. For a source checkout, use Node.js 20 or newer and run `npm ci` first.
2. Enter the remote device ID (6–16 digits) and hostname at the prompts to keep their values out of command history.

```powershell
$device = Read-Host 'Remote ToDesk device ID'
$targetHost = Read-Host 'Remote hostname'
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\Install-ToDesk.ps1 -DeviceId $device -ExpectedHost $targetHost
```

3. Restart Codex and ask “Check the remote Claude Code login over ToDesk without sending a message.” The `todesk_claude_check` tool connects to the configured computer and checks its hostname and Claude subscription login without prompting the model.

Installation only configures the local computer. The script stores the device ID, hostname and executable paths in `.local/todesk.json`, uses pip to install hash-pinned pywinpty 3.1.2 under `.local/todesk-python/`, and registers the `todesk-claude` MCP server and skill. Keep the installation in place and keep `.local/` private.

| Option | When to use it |
| --- | --- |
| `-CliPath`, `-CodexPath`, `-PythonPath`, `-PowerShellPath`, `-NodePath` | Supply absolute local executable paths if discovery fails. `-CliPath` points to `todesk-cli.exe`. |
| `-WheelDirectory` | Install offline from a directory containing `pywinpty-3.1.2-cp312-cp312-win_amd64.whl`. |
| `-SkipRegister` | Set up dependencies and device configuration only. |
| `-ReplaceExisting` | Migrate a conflicting private integration after checking ownership. This backs up and replaces the matching MCP registration, `SKILL.md` and `agents/openai.yaml`, leaving other files in place. |

### Resume a chat or start a discussion

**Persistent chat** uses `todesk_claude_chat`. On first use, ask “Initialize my fixed ToDesk chat and list remote Claude Code sessions. Wait for me to choose.” Existing users can start with `status`. Selecting a chat sends no message.

| Goal | Action |
| --- | --- |
| Initialize or check the target | `init` reserves the first chat ID. `status` returns the full current `session_id`. Expect `reserved` before the first message. |
| Choose an existing conversation | `list` returns up to 60 rows per page with optional `offset`. Use `inspect` with the complete ID to check the title, project and activity. After a human selection, `bind` with that ID and `confirmed: true` returns `bound`. |
| Send one turn | Check for `ready` or a first-use `reserved` via `status`. `send` takes the full bound `session_id`, a fresh `request_id` such as a UUID and a text-only `message` of up to 20,000 characters. Verify `received`, both IDs and a nonempty reply. |
| Check receipts | `history` shows only bridge turns for the selected conversation. It defaults to the last three turns and supports lookup by `request_id`. |

For example, ask “Send the selected ToDesk chat this question. Which of the two approaches is easier to verify?” Resuming loads the remote conversation in its original project. If the chat is busy, the project is unavailable or the state is `missing`, check the remote computer before proceeding. Keep the original session.

**Read-only discussions** use `todesk_claude_discuss` and leave the chat selection unchanged. Try “Discuss this cache failure with Claude over ToDesk for up to two rounds. Share only this error message.” Use `start` with `objective` and `host_message`. The default is three rounds, with `max_rounds` from 1 to 20. Use `continue` with the same discussion ID and a new message, `status` to review or `finish` to stop early. Active discussions expire on server restart or after an idle hour.

Git diffs are omitted. Only share explicitly authorized files using an absolute local `cwd` and relative `files`. Later rounds reread the initial file selection and reuse the initial context by default. Pass `files: []` and `context: ""` to omit both for a particular round. Check files and context for secrets first. Remote Claude has no editing or command tools. Connection failures never trigger a switch to local Claude.

### Records, troubleshooting and removal

#### Data handling

For each remote request, the bridge opens a temporary terminal, verifies the hostname and runs the included Python worker there. The remote CLI submits prompts and relevant context to the official Claude service against the remote subscription. Session lists return titles, project paths and IDs. The remote computer keeps bindings and plaintext bridge turns under `%LOCALAPPDATA%\ToDeskClaude\fixed`. Claude manages native chat history separately. The local computer saves discussion records as Markdown and JSON under `%LOCALAPPDATA%\ToDeskClaude\discussions`.

#### Connection failure

Check both sign-ins, terminal authorization, online status, the remote hostname, the standard PowerShell prompt and `py -3.12`. Stop on a hostname mismatch and independently verify the target. If terminal exit is unconfirmed, use the reported terminal name to check it in ToDesk.

#### Uncertain delivery

Never retry automatically. Check `status`, `history` and the remote conversation. If a turn stays `pending`, use `acknowledge` only with explicit human consent. Supply the full current `session_id`, original `request_id` and `confirmed: true`. This marks the turn `unconfirmed` without resending or retracting it.

#### Upgrade or remove

Rerun the optional installer from the new version directory and restart Codex after upgrading. To disable the integration, run `codex mcp remove todesk-claude` and remove the project-installed files from the Codex `todesk-claude` skill folder. Preserve any personal files or restore backups. Remove the local device settings and Python dependencies when no longer needed. Unregistering the server leaves existing records on both computers.
