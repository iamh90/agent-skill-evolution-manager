<p align="center"><img src="https://raw.githubusercontent.com/iamh90/self-evolution-system-for-agents-and-skills/main/docs/logo.svg" alt="" width="68" height="68"></p>

<h1 align="center">Self-Evolution System for Agents and Skills</h1>

<p align="center">Turn recurring feedback into rules you can test, reuse on similar tasks and withdraw later.<br>Designed for Windows with Codex as the primary integration. You can take your written rules to another agent.</p>

<p align="center"><a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/blob/main/README.ko.md">한국어</a></p>

**Current limitations.** By default, the system does not read conversations or learn automatically. Learning from daily tasks requires your permission and a tool that can verify feedback and results. Demos use synthetic data. Real-world model usage and long-term benefits remain unverified. The interface and detailed guides are in Chinese.

<p align="center"><a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/releases/tag/v0.9.0">Download v0.9.0</a> · <a href="docs/CHANGELOG.md">Changelog (Chinese)</a> · <a href="#try-an-offline-update">Quick start</a></p>

<a name="a-worked-example"></a>

## How feedback changes the next task

**The agent spots the problem first.** You’ve flagged hidden Submit buttons on several mobile forms. On the next one, your agent moves the button above the bottom menu before review.

**Switch skills without starting over.** You keep making list headings smaller and adding space between groups. Another approved design skill on the project does both in its first draft.

With your permission, the system turns recurring feedback into proposed rules. They apply to similar tasks only after tests pass and you approve.

*We used simulated feedback and test pages. The system supplied the rules. Connected tools checked and adjusted the layout.*

## What you can do

- **Learn from edits.** With permission, the system can suggest a layout from changes you make across drafts. Try a suggestion first or withdraw it later.
- **Choose what sticks.** Limit learning to a project, skill or type of preference. Review test results and timing before you adopt, defer or decline each suggestion.
- **Keep your edits through updates.** Originals and edits stay separate on your computer. The system tests merges on a copy. Conflicts or failed tests leave your version in place. Roll back any skill independently.
- **Keep your rules.** With your approval, the system saves rules and exceptions in plain text. You can still read and edit them after you stop using the system. Copies outside the system’s control remain in place when you withdraw a rule.

### Try an offline update

The v0.9.0 **summarization** demo shows how feedback changes the next reply, then walks through an update and rollback. It uses a fictional notice, preset replies and simulated approval, with no model calls.

To try it, extract [self-evolution-system-for-agents-and-skills-v0.9.0.zip](https://github.com/iamh90/self-evolution-system-for-agents-and-skills/releases/download/v0.9.0/self-evolution-system-for-agents-and-skills-v0.9.0.zip) and open PowerShell 7 in the `self-evolution-system-for-agents-and-skills` folder on Windows. You need Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 demo --offline --home "$PWD\demo-output"
~~~

**Expected result** The summary stays short and the calendar reminder updates independently. Look for this message in the Chinese terminal output.

> 文本总结保留简短结论，日历提醒独立更新成功

**Check the preference** The demo uses simulated feedback from three independent tasks. Initially, “Summarize this” gets a reply that starts with the weather. After tests and simulated approval, the same request gets the conclusion first. The terminal shows “活动改到周日，地点不变。” (“The event has moved to Sunday. The venue is unchanged.”)

**Check updates and rollback** The first two updates pass. The third would put the background first, so the system keeps the previous version. Rolling back just the summary skill leaves the answer short and the calendar reminder up to date. Compare the full checksums under **之前** (target) and **之后** (restored version). They should match within a run but can differ across runs.

**Read the report** Open `demo-*.html` in `demo-output/reports/` to see the state before rollback. **需核对** means the update is on hold for review. **已更新** means the file was written. You still need to check whether the host application can load it.

The launcher checks `SESAS_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

### Which edits carry over to the next article?

Run this command in the extracted folder. Eight fictional tasks simulate edits and delivery checks in a temporary directory. The demo reads no chats and makes no model calls.

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --working
~~~

Look for **独立依据** (independent tasks) at 3 and **新增提醒** (repeat reminders) at 0. After simulated approval, the notice and its text move together to the end of a new article. A required placement stays intact. Withdrawing the rule restores the original order.

A trusted integration must supply execution records and the actual changes. Retrieval, a matching result and independent acceptance are separate checks. Real model usage and long-term outcomes remain unverified.

[Integration and scope (Chinese)](docs/经验治理.md#当前任务协作与交付核对) · [Tests and limitations (Chinese)](docs/验收.md#任务协作续测)

### Learn from edits without asking for a rating

You move the notice from the top of three different articles to the end. If your editor can verify that you made and saved those edits, the system can suggest that placement for similar articles. You can try the change before you decide. Silence and default choices do not count as approval. Repeated edits to one draft count as one task.

Run this demo from the extracted folder. It simulates edits and approvals across 12 fictional tasks without reading your chats or documents or calling a model.

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --preferences
~~~

**What to check**　Look for **独立候选** (2 suggestions). One concerns the notice and the other a recurring list cleanup. The demo approves only the first. The notice moves to the end of a new article and returns to the top after withdrawal. **重复通知** (duplicate notices) and **主动评价请求** (rating requests) both stay at zero.

Live input is off by default. You authorize each source separately. The system checks the evidence and tests other tasks and exceptions before you decide which changes to adopt. You can also review why a step exists, which checks must stay and what a simpler workflow would cost.

[Connect, try and withdraw](docs/经验治理.md#日常偏好与过程复盘) · [Results and limits](docs/验收.md#日常偏好和优化方法) (in Chinese)

## Keep your guidance when you switch assistants

**Reuse your rules.** Suppose you want a one-line summary unless you ask for the full report. Keep the rule and its exception together. If your next agent supports project instructions, keep the relative paths and tell the agent when to read the document. Ask for a status update, then for details. Check both responses.

**Keep learning from feedback.** For Codex, the system includes a management skill in Chinese and an optional connection to task events. Developers can connect other agents through the [Python API or local JSON commands](docs/经验治理.md#智能体本机接入指南) (guide in Chinese). For automatic learning, the new platform must provide verifiable feedback and execution results with your permission.

Try these commands separately after extracting the package. They use temporary files and synthetic tasks and leave your instructions and chat history alone.

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --native
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --standards
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --history
~~~

1. **Portable guidance.** A review groups references that lack readable instructions. It reuses existing text and avoids repeating the same alert. Review the diff and approve it before writing.
2. **Rule review.** Merge duplicate testing requirements and keep the exception for planning discussions. A missed test calls for running the test.
3. **History import.** Three independent tasks yield one proposal. Importing the same batch again adds nothing. Import is off by default. Authorize a source and time range, then preview the facts before saving.

[Migration and withdrawal](docs/经验治理.md#独立文档与迁移) · [Independent reader test](docs/验收.md#独立文档与跨智能体迁移) · [Upgrade guide](docs/plan.md#升级到-v090) (in Chinese)

After we removed the temporary system and database, a standalone test program passed the same six tests in both the original and the new directory. Each agent still needs live testing to confirm that it finds the documents, follows the rules and learns from feedback.

## From feedback to an update

The system stores your preferences separately from the original skills on your Windows PC. Each user and project has separate records. You choose which skills can learn and which are observation-only. The system checks permissions and results for each agent and skill separately. It distinguishes your requests from the choices an agent makes on its own.

Save the original skill first. Ten edits to one task still count as one task. For routine feedback, the system waits for enough independent tasks and evidence of what worked before suggesting changes. In the manual review process below, you select rules to test, review the differences after the tests pass and approve the update before it takes effect.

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

Upgrading from v0.8.0? Stop writes, back up your data and extract the new package into a separate folder. Keep using `sesas.ps1` and the `sesas` Python package. First point `--home` to a copy of your data. Keep agent and skill data separate. [Upgrade guide, including older commands](docs/plan.md#升级到-v090) (in Chinese)

## Try the agent demo

Run the following commands from the same folder in PowerShell 7.

**Try a sequence of revisions.** The demo uses synthetic data and removes its temporary files when it exits.

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --revisions
~~~

- A button goes from 48 to 40 to 36 pixels. That counts as one task. You asked for a smaller button. The agent picked 36. Moving on after seeing the result provides only a weak signal. Without evidence that you saw it, acceptance is unknown.
- Three separate tasks support a shorter summary. After tests and approval, ordinary summaries show just the first line. Requests for details still get the full text. An update that breaks this exception is blocked.

The system does not monitor conversations or files. A host integration must supply authorized evidence. Manual edits require reliable authorship and a saved revision. Real model costs remain unknown without usage records. Commands and output are in Chinese.

[Integration guide in Chinese](docs/经验治理.md#连续修改与采用证据) · [Runnable example](sesas/revisions.py)

**Try per-user isolation.**

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline
~~~

Two people use the same assistant to read a check report. One wants just the verdict. The other needs the details. Both see the full report during review. After testing and approval, only the first person gets the short version. Pausing that rule brings the details back.

The host chooses skills first. A missing optional feature can be suggested only after comparable tasks show a benefit and permissions match. Declining it ends the prompt for that task. The host must implement the integration and any actual calls.

Regressions and hard limits block adoption. A significant cost increase requires review. Offline replays make no model calls. Missing provider usage is marked unverified. Back up the existing data, recheck pending changes, and keep agent data in a separate directory. The Python and local JSON interfaces start no network service.

[Integration and cost controls (Chinese)](docs/经验治理.md#智能体本机接入指南) · [Offline example](sesas/agent_cli.py)

## Manage your own skills

Run the system directly or use the optional [management skill](skill/self-evolution-system-for-agents-and-skills/SKILL.md) for Chinese instructions in Codex.

1. Keep a separate data directory on the same volume as the skills, outside all skill discovery paths. Run `scan` first, then preview `adopt`. Verify the original source commit before allowing upgrades. A local baseline alone supports recovery.
2. Review each instance's learning and update permissions separately. A single trial or a repeated edit does not establish a preference. Ordinary suggestions default to three independent tasks. Sharing a method within a domain requires at least five tasks across two matching skills. Explicit requests to remember a change still require review and tests.
3. Inspect `sync`, `diff` and `test` before approval. Check the current digest before applying changes. Use `history` and `rollback` for recovery. Export the data separately and keep revocations current when restoring.

The demo uses synthetic inputs. Running it does not collect conversations, install Codex hooks, enable scheduling or invoke a model. Keep private databases, reports and backups out of Git. The interface and detailed documentation are in Chinese.

[Operating guide](README.md) · [Data and recovery](docs/plan.md) · [Verification](docs/验收.md) · [Changelog](docs/CHANGELOG.md)
