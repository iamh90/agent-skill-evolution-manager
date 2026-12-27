<p align="center"><img src="https://raw.githubusercontent.com/iamh90/agent-skill-evolution-manager/main/docs/logo.svg" alt="" width="68" height="68"></p>

<h1 align="center">Agent &amp; Skill Evolution Manager</h1>

<p align="center">Keep the preferences you teach agents and skills across updates, and roll back a single change if it makes things worse.</p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/agent-skill-evolution-manager/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/agent-skill-evolution-manager/releases/tag/v0.5.2">Download v0.5.2</a> · <a href="#try-the-agent-demo">Agent demo</a> · <a href="#a-worked-example">Skill demo</a> · <a href="#manage-your-own-skills">Manage your skills</a></p>

Once you’ve tuned a skill to the way you work, replacing its files can undo those changes. Checking each update by hand takes time. On Windows, the manager stores your rules separately from the author’s versions so you can decide what to keep for each skill.

**v0.5.2** separates the change you requested from the value an agent picked. With authorized results from the host, you can also check whether a change reduced rework and how it affected runtime and token use.

Back up your data and extract the new package to a separate folder. The folder and command names from v0.4.0 still work. Use `--home` to point to the original data. Stop the old writer before switching. [Upgrade guide in Chinese](docs/plan.md#升级到-v052)

- **Learn from feedback you choose to share.** The manager turns recurring feedback into suggestions and filters out one-off experiments. Ten edits to one task still count as one task.
- **Keep each skill independent.** Set learning permissions per skill. Share a reusable method only with skills that fit the context and have your approval.
- **Test before updating.** Merge changes in a copy and run your existing tests. A conflict leaves the current version in place and shows you what needs review.
- **Undo one update at a time.** Inspect the version history and roll back a single skill without changing the others.

## From feedback to an update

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

## A worked example

**A list has 21 entries and each page holds 10. Will the last entry survive an update?**

Imagine preparing a list of event registrations. One fictional skill calculates the page count and another handles export settings. Your rule keeps the last page even if it contains just one entry.

- **Pagination keeps all 3 pages.** The first two updates preserve your rule. A third would return only 2 pages and omit entry 21. The manager catches this in a test copy and blocks the update. With exactly 20 entries, both versions return 2 pages.
- **Table export updates independently.** The new encoding setting and your column headers both survive. The demo checks and approves this update, then writes the files. Loading those files in a host application still needs a separate check.

![The Chinese report shows a blocked pagination update and a successful table export update before rollback.](docs/demo.png)

The screenshot shows the state before rollback. The demo then restores pagination to its original version and leaves the export skill on its new version.

### Try an offline update

To try it, extract `agent-skill-evolution-manager-v0.5.2.zip` and open PowerShell 7 in the `agent-skill-evolution-manager` folder on Windows. You need Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\asem.ps1 demo --offline --home "$PWD\demo-output"
~~~

The terminal prints this line in Chinese. It confirms that pagination kept 3 pages and the export skill updated independently.

> 清单分页保留 3 页，表格导出独立更新成功

Check that the digest after rollback matches the original. Open `demo-*.html` in `demo-output/reports/` to view the report offline.

The launcher checks `ASEM_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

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
