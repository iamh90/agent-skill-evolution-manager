<p align="center"><img src="https://raw.githubusercontent.com/iamh90/self-evolution-system-for-agents-and-skills/main/docs/logo.svg" alt="" width="68" height="68"></p>

<h1 align="center">智能体与技能<br>自进化系统</h1>

<p align="center">让智能体从你的反馈中持续进化，少犯同样的错，少改几遍稿。</p>

<p align="center"><b>简体中文</b> · <a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/blob/main/README.en.md">English</a> · <a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/blob/main/README.ko.md">한국어</a></p>

<p align="center"><a href="https://github.com/iamh90/self-evolution-system-for-agents-and-skills/releases/tag/v0.9.0">下载 v0.9.0</a> · <a href="docs/CHANGELOG.md">更新日志</a> · <a href="#先试一次离线更新">快速开始</a></p>

<a name="实际运行示例"></a>

## 自进化如何减少返工

**这次，智能体先发现了问题。** 你几次指出手机底部菜单挡住了“提交”按钮。再做表单时，智能体在交付前就把按钮移到了菜单上方。

**换个技能，也不用从头调。** 你多次把列表标题调小、组间留白加大。同一项目里，另一个获准的设计技能从初稿就沿用了这套排版。

真实会话接入默认关闭。经你授权，系统从多次任务的反馈中归纳改进建议。通过测试并经你批准后，才用于同类任务。

*两例均用模拟反馈和测试页面验证。系统提供规则，接入工具检查并调整布局。*

## 可以用它做什么

- **从实际修改中发现习惯**　对获准的稿件，系统能从你反复调整声明位置的操作中提出建议。可以先试用，也能逐条撤回。
- **控制学习范围**　可以只选一个项目、一项技能或一类偏好。按条查看建议、暂缓或拒绝，采用前核对测试和耗时。
- **升级保留修改**　原版和你的修改在本机分开保存。先在副本上合并测试，冲突或测试失败就保留当前版。可单独回滚任一技能。
- **换智能体也能用**　经你批准，规则和例外写入一份普通文档，支持项目指令的智能体可直接查阅。

### 先试一次离线更新

v0.9.0 下载包用**文本总结**演示反馈如何改变下次回答，以及技能升级和回滚。演示使用虚构通知、预设回答和模拟审批，不调用模型。

想亲自验证时，下载 [self-evolution-system-for-agents-and-skills-v0.9.0.zip](https://github.com/iamh90/self-evolution-system-for-agents-and-skills/releases/download/v0.9.0/self-evolution-system-for-agents-and-skills-v0.9.0.zip) ，解压后进入 `self-evolution-system-for-agents-and-skills` 目录。使用 Windows、PowerShell 7、Python 3.12 和 Git，无须安装第三方 Python 包。

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 demo --offline --home "$PWD\demo-output"
~~~

**预期结果**

> 文本总结保留简短结论，日历提醒独立更新成功

**核对偏好**　演示根据三个独立任务的模拟反馈生成建议。同样说“帮我总结一下”，原先的回答先讲天气。测试通过并模拟批准后，回答直接给出结论“活动改到周日，地点不变。”

**核对升级和回滚**　前两次升级都通过了测试。第三次更新要求先讲背景，与个人设置冲突，自进化系统保留了上一个版本。单独回滚总结技能后，回答依旧简短，日历提醒仍是新版。同一次运行中，“之前”和“之后”的完整校验值应一致，表示总结技能已恢复到目标版本。不同次运行的值可能不同。

**查看报告**　打开 `demo-output/reports/` 下的 `demo-*.html` 查看回滚前的状态。“已更新”表示文件已写入，外部应用能否加载仍需验证。

启动脚本优先查找 `SESAS_PYTHON` 指定的解释器，再尝试 Codex 自带的 Python 和系统命令。脚本受限时可直接使用 `python -B -X utf8 run.py --help` 查看命令。Windows PowerShell 5.1 入口需要系统允许执行本地脚本。

演示只使用虚构数据，不会接管现有技能、采集对话或开启后台任务。需要中文操作时可另行接入 [管理技能](skill/self-evolution-system-for-agents-and-skills/SKILL.md)。

### 哪些修改会影响下一篇文章

在解压目录运行下方命令。八个虚构任务模拟了写稿、修改和交付核对。演示在临时目录运行，不读取聊天、不调用模型。

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --working
~~~

应看到「独立依据」为 3，「新增提醒」为 0。模拟批准后，新稿的声明连同说明一起移到文末，必须保留原位置的稿件不变。撤回后恢复原顺序。

实际接入需要受信任的工具提供执行记录和修改前后的结果。系统能分开检查有没有找到经验、成果是否符合要求、验收是否通过。真实模型用量和长期效果尚未验证。

[接入与范围](docs/经验治理.md#当前任务协作与交付核对) · [测试与限制](docs/验收.md#任务协作续测)

### 没有写反馈，也能发现偏好吗？

连续写了三篇文章，你每次都把开头的声明移到了文末。接入工具能核实是你本人保存的改动时，系统可以提出一条建议。你可以先试用，再决定是否只对同类文章采用。沉默和默认选择不算认可，同一稿件反复修改只算一次。

从解压目录运行下面的演示。它用 12 个虚构任务模拟修改和审批，不读取聊天或个人文档，也不调用模型。

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --preferences
~~~

**核对结果**　应有 2 条候选，分别来自移动声明和重复整理清单。演示只批准了移动声明。新文章中的声明随之移到文末，撤回后回到开头。重复通知和主动评价请求均为 0。

真实接入默认关闭。使用前须单独授权来源，系统会核对修改依据、测试其他任务和例外，再由你决定采用哪一条。精简流程时还能检查原来的理由、必要步骤和额外开销。

[怎样接入、试用和撤回](docs/经验治理.md#日常偏好与过程复盘) · [对照结果与未验证范围](docs/验收.md#日常偏好和优化方法)

## 换智能体时，经验怎样带走

例如，你习惯先看一行交付摘要，主动要明细时才看全文。现在可以把这个做法和例外保存在一份专项文档里，项目入口只写何时去读。换助手时，保留文档和相对位置，按新助手的要求调整入口即可。

解压后可以分别试下面三条命令。演示用临时文件和虚构任务，不读取你的规范或聊天记录。

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --native
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --standards
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --history
~~~

1. **带走经验。** 整理时集中列出只有编号、缺少正文的经验。已有正文直接引用，同一缺口不会反复提醒。预览差异并批准后才写入。
2. **整理规范。** 两份验收要求合为一份，保留“仅讨论方案时除外”。如果只是漏做验收，就提示补做。
3. **用历史任务起步。** 三次独立任务形成一条建议，同批资料再次导入时新增为零。历史导入默认关闭，每次须限定来源和时间，预览后再决定是否入库。

[文档迁移与撤回](docs/经验治理.md#独立文档与迁移) · [独立读取测试](docs/验收.md#独立文档与跨智能体迁移) · [升级与回退](docs/plan.md#升级到-v090)

独立读取测试会移除临时自进化系统和资料库，验证只靠文档能否完成下一项任务。真实助手能否自动发现、读取并执行，取决于它支持的入口和配置。

## 从反馈到更新，经验如何保留下来

自进化系统在 Windows 电脑上把技能原件和个人设置分开保存，记录按用户和项目隔离。你决定哪些技能可以学习，哪些只能观察。自进化系统会区分你的要求和智能体自己的选择，并逐个核对智能体和技能的权限与实际效果。

先保存技能原件。同一个任务改十次也只算一次。独立任务和效果证据达到要求后，自进化系统才从普通反馈中提出建议。下图展示手动审阅流程。你先选出要保留的规则，测试通过后再看差异，批准后才更新。

```mermaid
flowchart TD
    F["从反馈提炼建议"] --> P["选定个人规则"]
    P --> C["在副本中合并"]
    U["作者更新"] --> C
    C --> T{"冲突检查与测试"}
    T -->|通过| R["审阅差异"]
    T -->|未通过| K["保留当前版"]
    R --> A["批准后更新"]
    A -.-> H["按需回滚"]
```

你还可以查看智能体的连续修改记录和效果复核功能。经授权接入后，可检查建议是否减少返工，以及耗时和模型用量如何变化。

从 v0.8.0 升级时，先停写、备份资料，再把新包解压到独立目录。程序目录和管理技能仍为 `self-evolution-system-for-agents-and-skills` ，继续使用 `sesas.ps1` 和 Python 包 `sesas` ，可运行 `python -B -X utf8 -m sesas --help` 。默认技能资料目录为 `SelfEvolutionSystemForAgentsAndSkills` 。先用 `--home` 指向旧库副本核对，智能体资料仍需单独指定。从更早版本升级还需核对[命令更名与升级步骤](docs/plan.md#升级到-v090)。

[版本变化](docs/CHANGELOG.md) · [数据与版本](docs/plan.md) · [登记经验](docs/经验治理.md) · [验证方法](docs/验收.md) · [设计参考](docs/research.md)

## 体验智能体进化

自进化系统提供 Python 接口和本机 JSON（结构化数据）命令。以下演示沿用上面的运行环境和程序目录。

**先看一次连续修改。** 这个演示使用合成资料，结束后清理临时目录。

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline --revisions
~~~

- 按钮从 48 调到 40，再调到 36 像素，算一个任务。你看过后转去改导航栏，至多算暂时接受。没有查看证据时只记为未知。
- 三个独立汇总任务提供了足够的采用和效果证据。经正反例测试和批准后，普通汇总只显示首行，要求明细时仍显示全文。会破坏明细的更新被拦截。

自进化系统不会自动读取聊天或文件。真实使用需要接入程序提供获准的修改摘要和实际结果。手改要有可靠的本人保存记录。没有用量记录时，真实模型成本仍未知。

[接入与反馈依据](docs/经验治理.md#连续修改与采用证据) · [本机执行示例](sesas/revisions.py) · [升级与回退](docs/plan.md#升级到-v090)

**再试同一智能体的用户隔离。**

~~~powershell
pwsh -NoProfile -File .\sesas.ps1 agent-demo --offline
~~~

两个人用同一个助手看检查报告。第一位只想看“检查通过”，第二位还要看“明细可查”。审核期间两人都看到完整报告。测试通过并批准后，只有第一位收到简短结论。暂停这条规则，两人又都能看到明细。演示在临时目录运行，结束即清理。

[开发者接入与权限](docs/经验治理.md) · [查看可执行示例](sesas/agent_cli.py) · [Python 接口](sesas/agents.py)

每位用户、每个项目有独立分区。请为智能体指定独立资料目录。已有技能可按授权只读引用。程序不启动网络服务，不自动接收真实会话，不会替代宿主的身份核实和操作确认。

## 没点名功能时，什么时候会提醒

先让智能体按原来的方式选用技能。任务已完成或依据不足时，自进化系统不读取技能说明、不提示、不重复调用。只有宿主报告遗漏，且相同版本和权限下的独立对照证明有用，才补充已选技能中的具体功能。

比如用户想让手机上的表格更好读。宿主已经完成排版时就结束。还存在横向滚动时，经过核验的可选分栏可以和相关建议一起提示，用户拒绝后本任务不再问。仅有说明、没有依赖或权限时不会执行。自进化系统不会自行接管 Codex。

[查看接入范围和操作步骤](docs/经验治理.md#按需补足原生遗漏) · [复核示例与限制](docs/验收.md)

## 管理自己的技能

以下命令是独立操作示例。先在 PowerShell 7 把变量替换为已核实的实际值。 `$data` 是持久资料库，必须与受管技能同卷，且在技能扫描范围外。 `$folder` 是独占可写的技能目录。 `$source` 是可信本地 Git 仓库，`$commit` 是原始安装时的完整提交号。 `$id` 、 `$rule` 、 `$proposal` 和 `$digest` 使用对应预览返回的完整编号或摘要。

同一个仓库可放多个技能。仅其他目录有改动时，当前技能不会提示升级或新增发布记录。个人经验仍按实例独立处理。

### 第一次保存原件

~~~powershell
.\sesas.ps1 scan $folder --home $data
.\sesas.ps1 adopt $folder --source $source --ref $commit --home $data
.\sesas.ps1 adopt $folder --source $source --ref $commit --home $data --digest $digest --apply
.\sesas.ps1 review $id --home $data
~~~

- 看清安装位置、来源、已有差异和唯一写入者后再接管。无法独占的目录只扫描。插件缓存、系统目录和自进化系统本身受保护。
- 找不到原始提交时同时省略 `--source` 和 `--ref` 。此时只保存本地基线，禁止升级。之后用 `bind-source $id $source $commit` 核实原提交，不能用作者最新版代替。子目录用 `--sub` 指定。公开 GitHub 源另需 `--network` ，该许可随实例保存。
- 项目专用副本加 `--project` 和完整项目目录。共用安装不指定项目。按安装位置和项目识别同名实例。一个项目的私有规则不能直接写进共用目录。
- 写操作默认预览，核对后把 `--apply` 加在同一命令后。要求审核摘要的操作还须加当前的 `--digest $digest` 。预览中的候选编号以正式落库后的返回值为准。演示、报告会按请求写出独立 HTML。 `--json` 提供完整字段，`--help` 查看参数。

### 学习和升级分开管理

| 选择 | 自进化系统会做什么 |
|---|---|
| 学习 off / observe | 关闭或仅观察。观察只保留最小标记，不补学观察期间的内容。 |
| 学习 suggest / review | 生成建议，或在运行处理命令时生成并验证候选。审阅后批准、发布。 |
| 学习 auto | 只有对应实例获准且通过全部门槛，才会自动采用低风险规则。 |
| 升级 off / notify / review / auto | 分别为关闭、只通知、生成待审候选和符合条件时自动采用。没有可靠来源时只能关闭。 |

~~~powershell
.\sesas.ps1 policy $id --learn review --update notify --home $data
.\sesas.ps1 group save $groupName --members $id $secondId --home $data
.\sesas.ps1 group list --home $data
.\sesas.ps1 policy --group $groupName --learn review --update notify --home $data
.\sesas.ps1 check --group $groupName --home $data
.\sesas.ps1 sync --group $groupName --home $data
~~~

分组只保存列明的成员。保存、移除分组和按组调整策略时使用当前预览摘要确认。 `group remove $groupName` 只移除清单。单次批量调整策略也可直接传逗号分隔的编号。分组不共享经验。多项规则需要明确的目标和逐项审阅。命令里使用 `--all` 之前先核实整个资料库。

#### 怎样设置证据门槛

用 `policy $id` 查看当前策略和各项门槛。按需设置一项或多项，例如 `policy $id --corrections 3 --successes 4 --review-days 60` 。分组设置须先预览并用当前摘要确认，成员不会互相复制规则。共享规则要同时满足各目标的证据门槛。门槛变化会让旧候选及审批失效，已发布版本保持不变。

| 参数 | 默认值 | 影响 |
|---|---|---|
| --corrections | 3 | 同一倾向有认可或验证依据的独立任务数 |
| --successes | 3 | 几次独立成功可形成效果线索 |
| --failures | 2 | 几次独立失败后提高同一建议的优先级 |
| --recoveries | 1 | 几个有失败和恢复两种证据的任务可形成效果线索 |
| --review-days | 90 | 多少天后在复核中提示检查时效，最长 3650 天 |
| --min-holdout | 5 | 自动采用所需的独立行为组数，最低 5 组 |

次数为 1 至 1000 的整数。成功和恢复只生成线索，不能证明个人偏好。保留集阈值上限为 1000。调整门槛不会自行启用采集、升级或自动采用。

### 按开发强度整理

把已经确认的同一倾向放在一起计数。同一任务反复改十次、开分支或重放只贡献一次。单技能默认 3 个独立任务。同领域共享需至少 5 个独立任务、2 个不同名称且能力匹配的技能，同名副本不凑数。个人设置中较高的门槛仍有效。

| 使用时机 | 会发生什么 |
|---|---|
| 录入反馈 | 先核对阶段、意图、作用范围和执行者。单页调整、试用、随口评价、只选一稿等不进入学习。没有认可或有效性依据的普通纠正只作线索，不生成可用规则。 |
| 达到门槛 | 通过 `feedback` 或 `collaborate` 提交获准的有效反馈时，只整理相同主题。明确要求记住时可用 `--remember` 或“记住这次修复：匿名结论”，及时记录并进入待审，不能自动发布。仅本次要求优先。 |
| 日常 | `cadence` 查看上次整理和本月复核。 `organize` 按当前日期和积累量预览，带 `--apply` 只整理资料库，不更新目录。一次性处理命令 `worker --apply` 还会消费队列、按策略同步并生成报告。繁忙时保存已提交线索，到下轮再核对。 |
| 每周 | 当地周一开始新周。首次运行集中归纳。周内重跑只核对新增主题，积累达标可提前整理。每周报告由处理命令另外生成，证据不足时整周可以没有变化。 |
| 每月 | 当月首次运行处理命令检查重复、冲突、偏好更正和过时依据。仅列待核项，原有偏好顺序保留。 |

所有自动操作都依赖已获授权的入口。未启用定时任务时，跨日、跨周和跨月工作在下一次手动运行相应命令时处理。历史版本中缺少归属依据的线索不自动补学。已有生效版本和原有单独设置保留。关闭或改为仅观察后再开启，旧的待学证据不能凑数。单独处理队列仍只做入库。手动用 `learn` 全量归纳时也受相同门槛约束， `learn --pending` 可复查待审项。

### 多技能协作

先按步骤判断谁实际执行、反馈针对什么，再判断方法适用对象。扫描到的名称与说明只提供能力建议。可为每个实例设置多个领域、能力、场景的组合。领域不限定为设计或开发。用 `profile` 查看建议，核实后逐个预览并确认。以下命令以程序目录为起点。将变量替换为对应实例编号和资料库路径。写入命令须另加 `--apply` ，标有摘要的动作还须带本次预览返回的 `--digest` 。

~~~powershell
$area = @{domain='设计';ability='动效';scene='交互'}
$profile = @{areas=@($area);share=$true} | ConvertTo-Json -Depth 5 -Compress
.\sesas.ps1 profile $id --home $data
$profile | .\sesas.ps1 profile $id --set --home $data
~~~

授权后再提交匿名摘要。下例是三个技能共同参与、只对动效提出反馈的情形。实际操作时按事实填写，缺少证据不能填“执行”或“用户认可”。同一个原始任务复用同一个匿名编号。

~~~powershell
$inputData = @{
    task=$origin
    steps=@(
        @{id=$layoutId;step='布局';role='主';proof='执行'}
        @{id=$visualId;step='视觉';role='主';proof='执行'}
        @{id=$id;step='动效';role='辅';proof='执行'}
    )
    step='动效'
    scope='domain'
    area=$area
    generalizable=$true
    cause='缺失'
    stage='用户认可'
    text='过渡结束后复核点击区域'
} | ConvertTo-Json -Depth 5 -Compress
$inputData | .\sesas.ps1 collaborate --home $data
.\sesas.ps1 sharing $secondId --home $data
.\sesas.ps1 sharing $secondId --method $method --action enable --home $data
.\sesas.ps1 lookup $secondId 交互 --home $data
~~~

- 只提到名字、读取说明、同名未区分、分工不清时先待核。同一步有多个执行者，需能确定唯一主责，或用 `actor` 指明有实际执行记录的目标。只批评动效时不改布局与视觉。
- `scope` 默认 `skill` 。 `turn` 只用于当前任务。 `project` 还需同项目， `domain` 需同领域， `global` 只跨领域复用相同能力和场景。后三项需要明确核实 `generalizable` 和对应授权。项目私有信息、专属风格、授权约束不得泛化。普通个人偏好不勾选共享。
- `sharing` 只列可核对的共享条目。新加入的同类技能确认能力和共享授权后也能发现。每个目标要单独预览和批准 `enable` 。会检查当前文件、权威依据、冲突、正反场景及启用的用例。没有行为用例时仅能说明结构与作用范围核验通过。单条经验只维护一份，通过 `lookup` 取用，不复制进各个技能正文。未调用查询的宿主不会自动收到它。
- `pause` 暂停一处， `rollback` 切回该处上个引用状态， `withdraw` 撤回该处且不能靠回滚恢复。 `revoke` 需从原始贡献实例预览并核对全部影响后整体撤回。重装或更换设备恢复时重新核对实例、学习权限和共享授权。
- 识别结合已提供的阶段、范围、职责、中文和英文常见限定语。复杂省略、反语及不同措辞的含义仍要结合当时任务核对。请先提炼匿名摘要，不粘贴对话原文。

### 从反馈走到发布

~~~powershell
.\sesas.ps1 feedback $id --kind correction --origin $origin --cause 缺失 --stage 用户认可 --home $data
.\sesas.ps1 learn --pending --home $data
.\sesas.ps1 rules list --instance $id --home $data
.\sesas.ps1 rules select $rule --home $data
.\sesas.ps1 check $id --home $data
.\sesas.ps1 sync $id --home $data
.\sesas.ps1 diff $proposal --home $data
.\sesas.ps1 test $proposal --home $data
.\sesas.ps1 approve $proposal --digest $digest --home $data
.\sesas.ps1 deploy $proposal --home $data
.\sesas.ps1 report --html --home $data
~~~

输入已脱敏的单行反馈。重试、复述或分支共用同一个原始编号。只有确实缺失且得到用户认可的纠正才填写上述归因和阶段。执行错误、规则冲突和环境故障分开处理。试用、讨论或重复成功不能单独确立长期偏好。反馈关联当时的版本，旧版线索和来源版本不明的记录须重新核实。已有经验原文只建索引，见 [经验的登记与更正](docs/经验治理.md)。

`sync` 的预览不会创建持久候选。加 `--apply` 才会保存结果，仍不切换技能。批准与发布分开执行，批准需使用保存候选时的摘要。多个候选一起发布用逗号分隔。只要有一项失败，整组恢复或等待安全恢复。检查命令的单项冲突不会阻止其他技能继续检查。

### 怎样验证一条规则

用 `case $id` 从标准输入读取单个 JSON 对象。下例沿用每页 10 条的规则。只有同时定义了 `ratio=0.1` 、 `step=1` 和 `round=up` 的技能才适用。另用 31 条记录验证最后一页也算在内，预期共 4 页。

~~~json
{"family":"最后一页","split":"holdout","kind":"scale","key":"ratio","input":31,"expected":4}
~~~

支持 contains 包含、absent 排除、option 选项和 scale 数值换算。按任务族区分 train 训练集和 holdout 保留集。每条规则另查指定范围内与范围外的差异。普通句子只能检查文本和路由，不能推断模型理解了语义。自动采用至少需要 5 组独立行为保留用例、两轮连续通过、目标改进、无风险阻断，学习和升级权限须分别满足。

`case $id --list` 核对现有用例。 `--retire $caseId` 停用，`--restore $caseId` 恢复。两者都须附 `--reason` 和当前预览摘要，保留原记录。改动后重新审阅，不能为通过回归随意弱化验收。冲突时先看 `sync` 返回的规则编号、失败用例与可计算的模拟差异。 `review $id` 只保留冲突关联编号，避免再次抄录用例内容。

### 怎样判断一次进化值不值得

自进化系统在已有回放中同时比较效果、耗时和 Token（模型用量单位）。先运行上面的智能体离线演示，或用 `test $proposal` 查看技能候选，用 `review $id` 看待审原因，用 `history $id` 看已采用版本。智能体的 `history` 和 `diagnose` 分别提供历史对照和下次核对重点。

| 看到的结果 | 含义与操作 |
|---|---|
| 回放模型调用数为 0，宿主记录未验证 | 本机只运行已有的文本和行为检查。不能由此推算实际使用模型的速度或费用 |
| 成本符合 | 仍要满足原有授权、独立用例和审阅要求 |
| 等待成本复核 | 保留当前版本。先看哪些指标改善、哪些变贵，再决定是否人工采用 |
| 禁止采用 | 出现退化或超限，先解决问题。额外授权摘要不能越过硬上限 |

默认将单项或整批增加至少 20%，并且多等至少 1 秒或多用至少 64 个 Token，视为需要审阅。两项分别判断。本机回放用 50 毫秒作为计时差的下限。默认单项候选上限为 120 秒、65,536 个 Token，可按目标调整。上限用于版本采用检查，不负责中止第三方正在执行的请求。

自进化系统不会为比较而重跑用户任务。开发者可从已授权的既有记录补充同输入、同环境的前后数据。未接入真实记录时沿用原有离线权限。对已录入宿主记录的目标，用量不完整时暂停自动采用。需要更严格的控制时，可设置必须有完整用量。具体操作见 [成本、审核和接入示例](docs/经验治理.md#低成本进化对照)。

## 撤回、重装与恢复

| 遇到的情况 | 操作与影响 |
|---|---|
| 只想让一个技能停止使用某条规则 | 用 `rules pause $rule --instance $id --reason $reason` 。恢复用 resume。核对摘要后确认，其他绑定不变。 |
| 错误提议或整条撤回 | `rules reject $rule` 驳回待审建议。 `rules revoke $rule` 撤回所有目标上的已选规则。随后逐项同步、验证、批准和发布，才能移除运行文件里的旧内容。 |
| 希望回到某个可用版本 | 先查 history，再用 rollback 预览。回滚创建新记录，排除已失效的规则。撤回和遗忘优先，其他实例不跟着回滚。 |
| 外部修改或重装 | 先用 `reconcile $id inspect` 查现场。import 吸收可无损分离的正文修改。rebuild 接受完全匹配的原始基准或个人正文，upstream 核对同源完整新版。后两项保留原版本和重装现场，重建待审阅候选。受管块被手改时先保留副本。 |
| 原来源或项目搬迁 | 原 Git 仓库换址使用 `bind-source $id $source $commit --relocate` ，只认相同提交及完整内容。项目迁移须在原目录已不在时给 rebind 加上 `--project` 和新项目绝对路径，保持项目内的相对位置不变。 |
| 运行被打断 | `recover` 先看未完成事务。已知现场可按日志恢复，状态不明时保留现状，等待核对。 |

~~~powershell
.\sesas.ps1 history $id --home $data
.\sesas.ps1 rollback $id --to $release --home $data
.\sesas.ps1 reconcile $id inspect --home $data
.\sesas.ps1 recover --home $data
.\sesas.ps1 export $zip --home $data
.\sesas.ps1 import $zip --home $newData --current $data
.\sesas.ps1 extract $id $release $emptyPath --home $newData
.\sesas.ps1 rebind $id $emptyPath --home $newData
~~~

### 导出前先核对排队反馈

`queue` 只查看待处理反馈、过期标记和异常文件的数量。`queue --apply` 仅按当前许可处理队列，不归纳、联网、更新或发布。超过 48 小时的普通标记会清理，明确纠正保留证据，达到建议门槛后作为待核对的历史线索。若在此期间停用采集、撤回或要求遗忘，不会重新补录。异常文件单独隔离。导出及对照原库恢复时，未处理的明确反馈或异常队列会阻止操作。处理后重新预览。手工反馈直接记入资料库，无须经过队列。

1. 导出到未使用的新文件名。单独保管本次输出的治理摘要 epoch，每次增加反馈、修订经验、撤回、变更用例、分组或门槛后重新导出。压缩包内的规则和用例清单可直接查看。不要手改清单或上传私人资料库、快照和导出包。
2. 导入只接受可信备份和不存在的目标目录。优先用 `--current` 对照原资料库。原库不在时用另行保管的最新 `--epoch` 。初次交付包的旧摘要没有绑定资料库身份，需要在原库仍可用时核验或重新导出。无法仅靠旧包判断后续撤回。
3. 导入、提取和重绑均先预览再按对应摘要执行。目标目录在提取前须不存在。旧快照含撤回或暂停项时，给 extract 和 rebind 同时选择 `--filtered` ，逐一核对排除项。每个实例核对后才能解除恢复隔离，默认只观察并关闭升级，原来已解除管理的实例继续关闭。
4. 程序升级后请为未发布的旧候选重新执行 sync、test 和 approve。原资料、原审批历史和已发布版本保留。本版不自动清理历史版本，请留意资料库所在卷的可用空间。

## 需要时再启用的功能

- `hooks plan` 、 `hooks install` 和 `hooks remove` 都要明确指定 `--codex-home` 和 `--home` 。增删使用对应预览摘要。宿主的信任由本人决定。单行匿名标记如“$demo 纠正：保留标题”仅表示普通纠正。“认可”“验证有效”和“记住”各按实际含义使用。有根任务编号时按根任务合并，没有时保守地按会话去重。隐式使用、重名歧义、未信任或无法确认时用手工反馈。运行时与程序目录变化后先核对原登记。
- `worker --apply` 执行一次队列处理、更新检查和周期汇总。只有明确选择系统调度之后才会按当前用户在每天 19 点空闲时尝试运行。 `schedule enable` 和 `schedule disable` 分别先预览，再核对摘要。实机计划任务尚未启用验证。
- `suggest` 只向本机 Ollama 发送经过筛选的单行匿名内容，默认模型预算为零，仅观察和关闭学习时不允许分析。按项目和日期设 `--calls` 与 `--bytes` ，单次连接等待用 `--timeout` 。本机服务可能具备远程能力，使用前需确认服务和所选模型已离线。建议不会自动写入规则。
- 退出码 0 表示成功或无变化，2 为参数错误，3 需审阅，4 为冲突或漂移，5 为验证失败，6 为运行错误。批量命令逐项列出结果，并返回最高严重级别。详细输出和本机路径仅供本地核对。

## 安装与退出

希望另存程序时，选择一个不存在、末级名称为 `self-evolution-system-for-agents-and-skills` 的独立程序目录。程序和资料库分开存放。下列命令先预览，核对后追加 `-Apply` 。

~~~powershell
.\install.ps1 -Destination $program
.\install.ps1 -Destination $program -Remove
~~~

更新自进化系统时保留独立资料库。先在旧版核对并停用已授权的任务和钩子，再确认队列已处理。使用新版只读核对原库，检查原件与回滚历史。程序可直接从新解压目录运行，也可先安装到另一个父目录下。旧版卸载请用原来随它安装的 install.ps1，避免混用不同版本的文件清单。原库有版本继承和撤回记录，需要先核对再迁移。不要把两个版本配置成同一个库的两个常驻写入者。

退出前先对已启用的任务和钩子分别停用。 `uninstall --mode keep` 停止学习与升级并保留成品，restore 恢复到接管前版本，detach 解除跟踪并保留当前文件。三种模式都保留资料库和历史。正式退出管理须另加 `--home $data --apply` 。最后再移除程序。卸载只移除清单内经核对未变的程序文件，用户额外添加的资料保留。
