# Verification · v0.8.0

- Windows x64 with Node.js 24.21.0 and Python 3.12 passed 71 Node tests and 12 Python tests. To repeat after `npm ci`, run `npm test`, `python -I -B skills/todesk-claude/scripts/test_link.py` and `python -I -B skills/todesk-claude/scripts/test_fixed.py`.
- Installed the optional integration with Windows PowerShell 5.1, a separate Codex home and the hash-checked pywinpty wheel. Verified the Codex entry, the 480-second tool timeout, the skill and its display metadata. The MCP stdio server listed all three tools offline.
- Tested the Windows ConPTY transport against simulated ToDesk and Claude endpoints. The login check succeeded, the fixed session ID survived reconnection, and an unexpected hostname stopped the exchange before the worker or request was sent. The test terminals closed. No live workstation or Claude subscription was used for these checks.

## Earlier v0.7.1 verification

- 62 automated tests pass on Windows. The three new regression tests failed against v0.7.0 before the fix: a 90,000-line rewrite, a 140,000-line unchanged suffix, and an approved edit that previously rolled back after writing.
- The approved edit uses a 90KB original and 100KB replacement, both inside the existing file limits. The replacement stays applied, the backup preserves the original, and Markdown/JSON discussion records save the applied status, line counts and bounded diff. No live model call is needed to reproduce or verify this failure.

## Earlier v0.7.0 verification

- 59 automated tests pass on Windows, adding Markdown containment and CJK bold handling, unified diffs, newest-exchange tool output, topics without cwd, plain folders without git, truncated and refused diffs, CLI discovery across desktop/native/npm layouts, outdated-CLI reasons, login actions and recovery from a CLI removed by a client update.
- The installer ran under Windows PowerShell 5.1 with `-SkipRegister` in a separate copy: it found the same Claude Code 2.1.295 and Codex CLI 0.162.0-alpha.2 as the existing configuration, reported both logins as valid, chose system Node, and the doctor step passed. A missing `-CodexPath` produced the expected readable error.
- One real logged-in Codex `ask` call without cwd or git returned a normal answer. No discussion or edit run against a live peer was repeated for this release; their CLI invocation is unchanged from v0.6.0 apart from prompt wording.
- All 20 previously saved discussion records render in the new Markdown format without errors.

## Earlier v0.6.0 verification

- 47 automated tests pass on Windows, covering native title discovery, SQLite/file fallback, approximate/duplicate matching, Windows namespaced paths, human candidate choice, expiring tickets, immutable file copies, binary references, scope/credential/link checks, busy turns, target changes, per-session locks, uncertain delivery, recursion and replayable receipts, plus all earlier discussion/edit behavior.
- Real logged-in Claude Code 2.1.295 and Codex CLI 0.162.0-alpha.2 each received a UTF-8 test file through the official MCP SDK into a separately created native conversation. Each response included the file's unique HANDOFF marker; the selected native transcript contained the delivery ID and file content. A repeat returned the original receipt without another model turn. Target project directories were checked after delivery.
- Existing user conversations were not used as delivery targets. Test sender messages came from the demo script. No API key was used. Live client-window refresh was not verified; users may need to reload/resume the target conversation.

## Earlier v0.5.0 verification

- 35 automated tests pass on Windows, including explicit edit authorization, immutable scope, protected paths, new files, full-batch validation, changed-file conflicts, junction/hard-link rejection, backups, write-failure rollback and preservation of external edits. MCP discovery advertises edit access in both directions; one-pass tools remain read-only.
- Real logged-in Claude Code 2.1.286 and Codex CLI 0.160.0 each completed an edit discussion through MCP using their CLI default model/effort. Each modified an isolated demo file and created a new note file; the bridge confirmed writes, backed up originals, and saved permissions and application results in Markdown/JSON records. The host messages were supplied by the demo script.
- The edited demo behavior was checked by the host: average([]) throws RangeError; average([1,2,3]) returns 2; average([5]) returns 5. The shipped demo source was not modified.

## Earlier v0.4.0 verification


- 25 automated tests pass on Windows without model/API calls. They cover MCP discovery on both peers, CLI model/effort arguments, inherited effort overrides, model ID validation, requested versus reported settings, per-round setting persistence/change/reset, transcript files, disk-write errors, read-only arguments, credential cleanup, path/input limits, timeout termination, round caps, early stopping, failure/expiry/concurrency behavior, and configuration/skill registration.
- Real logged-in Codex CLI single-pass review passed through both the direct adapter and the official MCP SDK client.
- Real Codex CLI two-round Debug discussion passed through MCP, preserving first-round reasoning, closing at exactly two attempts and leaving the source unchanged. The test host messages were supplied by the demo script, not a Claude model.
- Real subscription Claude CLI 2.1.286 and Codex CLI 0.160.0 discussion calls passed through MCP with explicit model/effort parameters: Claude `claude-opus-5-5` / `medium`, and Codex `gpt-6.1-sol` / `medium`. Requested settings were saved in both record formats and the demo source was unchanged. The verification host messages came from the demo script. CLI-reported model usage is stored only when provided; effective effort is not inferred.
- Node runtime for the Windows release is official 24.21.0 x64, verified against the pinned official SHA-256. Runtime/dependencies ship in the installer; user credentials, local configuration and private demo results do not.
- The self-extracting EXE was exercised in extraction-only mode. All 25 tests passed from the extracted runtime/package. The original v0.3.0 installer registration was also tested with Windows PowerShell 5.1 against a fresh temporary user profile using the real official CLIs; both MCP registrations and both skill files were created without changing the real user profile.

Installed clients and MCP loading vary by host version. Restart both conversations after installation; authenticate each official CLI with its subscription before running model demos.
