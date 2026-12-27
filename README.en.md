<h1 align="center">Skill Evolution Manager</h1>

<p align="center">Merge upstream skill updates on Windows while keeping your own rules. Test and roll back each skill independently.</p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.md">简体中文</a> · <b>English</b> · <a href="https://github.com/iamh90/skill-evolution-manager/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/skill-evolution-manager/releases/tag/v0.2.0">Download v0.2.0</a> · <a href="#try-an-offline-update">Try the demo</a> · <a href="#manage-your-own-skills">Manage your skills</a></p>

![A rounding conflict blocks the pricing update. The Korean translation skill updates independently.](https://raw.githubusercontent.com/iamh90/skill-evolution-manager/main/docs/demo.png)

The pricing update was blocked. The Korean translation files were updated and still need verification in the host. This Chinese report shows the sample data before rollback.

## Try an offline update

Open PowerShell 7 in the project directory. Use Python 3.12 and Git. No third-party Python packages are required.

~~~powershell
pwsh -NoProfile -File .\skillevo.ps1 demo --offline --home "$PWD\demo-output"
~~~

The command prints its results in Chinese. Look for this line.

> 报价向下取整被拦截，韩语翻译独立更新成功

For an input of 10,100, a local rule produces a quote of 11,000. Two upstream updates preserve that result. The third would return 10,900, so the regression test blocks it. The demo then rolls back the pricing skill. Check that the before and after digests match and open `demo-*.html` in `demo-output/reports/` to review the conflict offline.

The launcher checks `SKILLEVO_PYTHON`, the Codex Python runtime and then your system Python. If script execution is restricted, run `python -B -X utf8 run.py --help` and pass the same subcommands. You can run directly from the extracted folder. PowerShell 5.1 requires permission to run local scripts.

## Manage your own skills

1. Keep a separate data directory on the same volume as the skills, outside all skill discovery paths. Run `scan` first, then preview `adopt`. Verify the original source commit before allowing upgrades. A local baseline alone supports recovery.
2. Review each instance's learning and update permissions separately. A single trial or a repeated edit does not establish a preference. Ordinary suggestions default to three independent tasks. Sharing a method within a domain requires at least five tasks across two matching skills. Explicit requests to remember a change still require review and tests.
3. Inspect `sync`, `diff` and `test` before approval. Check the current digest before applying changes. Use `history` and `rollback` for recovery. Export the data separately and keep revocations current when restoring.

The demo uses synthetic inputs. Running it does not collect conversations, install Codex hooks, enable scheduling or invoke a model. Keep private databases, reports and backups out of Git. The interface and detailed documentation are in Chinese.

[Operating guide](README.md) · [Data and recovery](docs/plan.md) · [Verification](docs/验收.md) · [Changelog](docs/CHANGELOG.md)
