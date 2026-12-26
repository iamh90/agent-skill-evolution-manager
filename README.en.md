<h1 align="center">Skill Evolution Manager</h1>

<p align="center">Keep local edits when updating skills on Windows. Review conflicts and roll back each skill independently.</p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/releases/tag/v0.2.0">Download v0.2.0</a></p>

## Try an offline update

Open PowerShell 7 in the project directory. Use Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\skillevo.ps1 demo --offline --home "$PWD\demo-output"
~~~

The command prints its results in Chinese. Look for this line.

> 报价向下取整被拦截，韩语翻译独立更新成功

Two upstream updates preserve a local pricing rule. A third would change a quote from 11,000 to 10,900. The regression test blocks it while an unrelated translation skill updates successfully. The demo then rolls back the pricing skill. Compare the before and after digests and open the HTML report in **demo-output** to inspect the conflict.

The launcher checks `SKILLEVO_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

## Manage your own skills

1. Keep a separate data directory on the same volume as the skills, outside all skill discovery paths. Run `scan` first, then preview `adopt`. Verify the original source commit before allowing upgrades. A local baseline alone supports recovery.
2. Review each instance's learning and update permissions separately. A single trial or a repeated edit does not establish a preference. Ordinary suggestions default to three independent tasks. Sharing a method within a domain requires at least five tasks across two matching skills. Explicit requests to remember a change still require review and tests.
3. Inspect `sync`, `diff` and `test` before approval. Check the current digest before applying changes. Use `history` and `rollback` for recovery. Export the data separately and keep revocations current when restoring.

The demo uses synthetic inputs. Running it does not collect conversations, install Codex hooks, enable scheduling or invoke a model. Keep private databases, reports and backups out of Git. The interface and detailed documentation are in Chinese.

[Operating guide](README.md) · [Data and recovery](docs/plan.md) · [Verification](docs/验收.md) · [Changelog](docs/CHANGELOG.md)
