<p align="center"><img src="https://raw.githubusercontent.com/iamh90/agent-skill-evolution-manager/main/docs/logo.svg" alt="" width="68" height="68"></p>

<h1 align="center">Agent &amp; Skill Evolution Manager</h1>

<p align="center">Teach your AI how you work. Keep those improvements across updates.</p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/releases/tag/v0.6.0">Download v0.6.0</a> · <a href="#manage-your-own-skills">Manage your skills</a><br><a href="#try-the-agent-demo">Agent demo</a> · <a href="#a-worked-example">Summary demo</a></p>

Do you have to teach every new assistant the same preferences? Have you ever put off a skill update because it might undo your changes?

Agent & Skill Evolution Manager keeps your preferences separate from the author’s releases on your Windows PC. You can reuse proven ways of working across agents and skills and try new versions without giving up your changes.

- **Fewer reminders.** Recurring feedback you authorize becomes a suggestion. Once tested and approved, it can guide future tasks. One-off experiments stay with the task.
- **Take your preferences with you.** Once you approve the changes, another assistant that supports project instructions can read the same guidance and exceptions. Each managed agent or skill still needs permission and its own checks.
- **Your changes survive updates.** Merge new features with your rules. If they conflict, the current version stays in place and you can inspect the differences.
- **Catch regressions early.** Run tests on a copy first. A failing test blocks the update before it can disrupt your work.
- **Roll back one skill.** Each skill has its own version history. Restore one without changing the others.
- **Control over your data.** Keep records on your PC, separated by user and project. Choose which skills may learn and which to monitor without changing them.

## A worked example

| Before | Now |
| --- | --- |
| Summarize this. Lead with the conclusion and keep it short. | Summarize this. |

The shorter request used to get an explanation about the weather first. Now it gets straight to the same answer as the longer one. **The event has moved to Sunday. The venue is unchanged.**

The demo uses simulated feedback from three independent tasks. After tests and a simulated approval, the skill applies the preference to a new notice. The answers use preset sentences. No model runs.

### Does the preference survive a skill update?

The first two updates kept both the author’s new heading and your preference for a short answer. The third would have put the weather first. The manager blocked it while the calendar reminder updated normally. Rolling back just the summary skill kept the answer short and left the calendar on its new version.

### Try an offline update

To try it, extract [agent-skill-evolution-manager-v0.6.0.zip](https://github.com/iamh90/agent-skill-evolution-manager/releases/download/v0.6.0/agent-skill-evolution-manager-v0.6.0.zip) and open PowerShell 7 in the `agent-skill-evolution-manager` folder on Windows. You need Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\asem.ps1 demo --offline --home "$PWD\demo-output"
~~~

**Expected result** The summary stays short and the calendar reminder updates independently. Look for this message in the Chinese terminal output.

> 文本总结保留简短结论，日历提醒独立更新成功

**Verify the rollback** Compare the full checksums under **之前** (target version) and **之后** (restored version) in the same run. They should match. Values can differ between runs.

**Read the report** Open `demo-*.html` in `demo-output/reports/` to see the state before rollback. **需核对** means the update is on hold for review. **已更新** means the file was written. You still need to check whether the host application can load it.

The launcher checks `ASEM_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

## v0.6.0 · Keep your guidance when you switch assistants

Suppose you usually want a one-line delivery summary, but ask for the full report on occasion. Store the rule and its exception together in a plain Markdown file. The project instructions tell the assistant when to read it. Keep the relative paths and adapt the entry file for the next assistant.

Try these commands separately after extracting the package. They use temporary files and synthetic tasks and leave your instructions and chat history alone.

~~~powershell
pwsh -NoProfile -File .\asem.ps1 agent-demo --offline --native
pwsh -NoProfile -File .\asem.ps1 agent-demo --offline --standards
pwsh -NoProfile -File .\asem.ps1 agent-demo --offline --history
~~~

1. **Portable guidance.** A review groups references that lack readable instructions. It reuses existing text and avoids repeating the same alert. Review the diff and approve it before writing.
2. **Rule review.** Merge duplicate testing requirements and keep the exception for planning discussions. A missed test calls for running the test.
3. **History import.** Three independent tasks yield one proposal. Importing the same batch again adds nothing. Import is off by default. Authorize a source and time range, then preview the facts before saving.

[Migration and withdrawal](docs/经验治理.md#独立文档与迁移) · [Independent reader test](docs/验收.md#独立文档与跨智能体迁移) · [Upgrade guide](docs/plan.md#升级到-v060) (in Chinese)

The separate reader test removes the temporary manager and database before the next task. Automatic discovery and execution depend on the assistant and its configuration.

## From feedback to an update

Save the original skill first. Ten edits to one task still count as one task. For routine feedback, the manager waits for enough independent tasks and evidence of what worked before suggesting changes. In the manual review process below, you select rules to test, review the differences after the tests pass and approve the update before it takes effect.

```mermaid
flowchart TD
    F["Feedback"] --> P["Select rules"]
    P --> C["Merge in a copy"]
    U["Author update"] --> C
    C --> T{"Checks pass?"}
    T -->|Pass| R["Review changes"]
    T -->|Fail| K["Skip update"]
    R --> A["Approve & apply"]
    A -.-> H["Roll back"]
```

With authorized data from the host, you can also review an agent’s revisions and compare rework, runtime and token use.

Back up your data and extract the new package to a separate folder. The folder and command names from v0.4.0 still work. Use `--home` to point to the original data. Stop the old writer before switching. [Upgrade guide in Chinese](docs/plan.md#升级到-v060)

## Try the agent demo

Run the following commands from the same folder in PowerShell 7.

**Try a sequence of revisions.** The demo uses synthetic data and removes its temporary files when it exits.

~~~powershell
pwsh -NoProfile -File .\asem.ps1 agent-demo --offline --revisions
~~~

- A button goes from 48 to 40 to 36 pixels. That counts as one task. You asked for a smaller button. The agent picked 36. Moving on after seeing the result provides only a weak signal. Without evidence that you saw it, acceptance is unknown.
- Three separate tasks support a shorter summary. After tests and approval, ordinary summaries show just the first line. Requests for details still get the full text. An update that breaks this exception is blocked.

The manager does not monitor conversations or files. A host integration must supply authorized evidence. Manual edits require reliable authorship and a saved revision. Real model costs remain unknown without usage records. Commands and output are in Chinese.

[Integration guide in Chinese](docs/经验治理.md#连续修改与采用证据) · [Runnable example](asem/revisions.py)

**Try per-user isolation.**

~~~powershell
pwsh -NoProfile -File .\asem.ps1 agent-demo --offline
~~~

Two people use the same assistant to read a check report. One wants just the verdict. The other needs the details. Both see the full report during review. After testing and approval, only the first person gets the short version. Pausing that rule brings the details back.

The host chooses skills first. A missing optional feature can be suggested only after comparable tasks show a benefit and permissions match. Declining it ends the prompt for that task. The host must implement the integration and any actual calls.

Regressions and hard limits block adoption. A significant cost increase requires review. Offline replays make no model calls. Missing provider usage is marked unverified. Back up the existing data, recheck pending changes, and keep agent data in a separate directory. The Python and local JSON interfaces start no network service.

[Integration and cost controls (Chinese)](docs/经验治理.md#智能体本机接入指南) · [Offline example](asem/agent_cli.py)

## Manage your own skills

Run the manager directly or use the optional [management skill](skill/agent-skill-evolution-manager/SKILL.md) for Chinese instructions in Codex.

1. Keep a separate data directory on the same volume as the skills, outside all skill discovery paths. Run `scan` first, then preview `adopt`. Verify the original source commit before allowing upgrades. A local baseline alone supports recovery.
2. Review each instance's learning and update permissions separately. A single trial or a repeated edit does not establish a preference. Ordinary suggestions default to three independent tasks. Sharing a method within a domain requires at least five tasks across two matching skills. Explicit requests to remember a change still require review and tests.
3. Inspect `sync`, `diff` and `test` before approval. Check the current digest before applying changes. Use `history` and `rollback` for recovery. Export the data separately and keep revocations current when restoring.

The demo uses synthetic inputs. Running it does not collect conversations, install Codex hooks, enable scheduling or invoke a model. Keep private databases, reports and backups out of Git. The interface and detailed documentation are in Chinese.

[Operating guide](README.md) · [Data and recovery](docs/plan.md) · [Verification](docs/验收.md) · [Changelog](docs/CHANGELOG.md)
