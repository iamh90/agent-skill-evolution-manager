<p align="center"><img src="https://raw.githubusercontent.com/iamh90/agent-skill-evolution-manager/main/docs/logo.svg" alt="" width="68" height="68"></p>

<h1 align="center">Agent &amp; Skill Evolution Manager</h1>

<p align="center">Teach agents and skills how you work. Keep approved preferences through updates and roll back one skill at a time.</p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/releases/tag/v0.5.3">Download v0.5.3</a> · <a href="#try-the-agent-demo">Agent demo</a> · <a href="#a-worked-example">Meeting notes demo</a> · <a href="#manage-your-own-skills">Manage your skills</a></p>

Agent & Skill Evolution Manager runs locally on Windows. It turns feedback you authorize into suggestions, tests changes in a copy and lets you decide what to apply. It stores your preferences separately from the author’s files. Run it directly or use the optional management skill for Chinese instructions in Codex.

## A worked example

**Will you still have to ask for owners and deadlines after the next meeting?**

Imagine a skill that writes your meeting notes as one paragraph. After a planning meeting, a budget review and a retrospective, you confirm the same request each time.

> Start with the decision. Then list the action, its owner and the deadline. Mark anything undecided as “To be confirmed.”

In this offline demo the first two confirmations produce no suggestion. After the third, the manager proposes a format for this project’s meeting notes skill. A separate test checks that missing owners and deadlines stay unassigned. The skill changes only after tests pass and the demo simulates approval. A one-off request to put attendees first expires.

**The fourth meeting comes with no formatting reminder.** Here is how the original skill would present the same meeting.

> The team discussed event registration and decided to open it on Friday. Lin will publish the registration link by Thursday at 17:00.

With the approved preference, the same facts are easier to find.

| Decision | Action | Owner | Deadline |
| --- | --- | --- | --- |
| Open registration on Friday | Publish the registration link | Lin | Thursday, 17:00 |

**Does the format survive an update?** The first two updates preserve it. A third would restore paragraph mode, so the manager blocks that update. The calendar reminder skill updates independently. Rolling back the notes skill to the first approved format leaves the reminder on its new version.

![Chinese report before rollback showing both formats, the blocked notes update and the successful calendar update.](docs/demo.png)

Meetings, feedback and approvals are simulated. The demo formats preset fields according to the skill file and runs the actual suggestion, test, merge and rollback steps. It does not record audio, transcribe meetings, call a model or verify loading in an external host.

### Try an offline update

To try it, extract `agent-skill-evolution-manager-v0.5.3.zip` and open PowerShell 7 in the `agent-skill-evolution-manager` folder on Windows. You need Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\asem.ps1 demo --offline --home "$PWD\demo-output"
~~~

This line in the Chinese output confirms that the meeting format survived and the calendar reminder updated independently.

> 会议纪要保留个人格式，日历提醒独立更新成功

Check that the digest after rollback matches the original. Open `demo-*.html` in `demo-output/reports/` to view the report offline.

The launcher checks `ASEM_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

## From feedback to an update

- **Learn from feedback you choose to share.** The manager turns recurring feedback into suggestions and filters out one-off experiments. Ten edits to one task still count as one task.
- **Keep each skill independent.** Set learning permissions per skill. Share a reusable method only with skills that fit the context and have your approval.
- **Test before updating.** Merge changes in a copy and run your existing tests. A conflict leaves the current version in place and shows you what needs review.
- **Undo one update at a time.** Inspect the version history and roll back a single skill without changing the others.

Save the original skill first. When feedback meets the learning criteria, the manager proposes changes. In this manual review workflow, you select the rules to test with an update and decide whether to apply it.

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

With authorized data from the host, v0.5.3 also lets you review an agent’s revisions and compare rework, runtime and token use.

Back up your data and extract the new package to a separate folder. The folder and command names from v0.4.0 still work. Use `--home` to point to the original data. Stop the old writer before switching. [Upgrade guide in Chinese](docs/plan.md#升级到-v053)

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

1. Keep a separate data directory on the same volume as the skills, outside all skill discovery paths. Run `scan` first, then preview `adopt`. Verify the original source commit before allowing upgrades. A local baseline alone supports recovery.
2. Review each instance's learning and update permissions separately. A single trial or a repeated edit does not establish a preference. Ordinary suggestions default to three independent tasks. Sharing a method within a domain requires at least five tasks across two matching skills. Explicit requests to remember a change still require review and tests.
3. Inspect `sync`, `diff` and `test` before approval. Check the current digest before applying changes. Use `history` and `rollback` for recovery. Export the data separately and keep revocations current when restoring.

The demo uses synthetic inputs. Running it does not collect conversations, install Codex hooks, enable scheduling or invoke a model. Keep private databases, reports and backups out of Git. The interface and detailed documentation are in Chinese.

[Operating guide](README.md) · [Data and recovery](docs/plan.md) · [Verification](docs/验收.md) · [Changelog](docs/CHANGELOG.md)
