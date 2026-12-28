# 设计参考

这些项目提供设计思路。运行时使用 Python 标准库和独立的 Git 进程，安装包不分发下列项目的程序或模型。

| 项目 | 在这里怎样应用 |
|---|---|
| [Skillshare](https://github.com/runkids/skillshare) | 同步前核对本地改动，避免多个写入者覆盖同一份技能。 |
| [SkillOpt](https://github.com/microsoft/SkillOpt) | 集中归纳证据，分开维护学习数据与独立保留用例。 |
| [Lamarck](https://github.com/newdee/lamarck-skill) | 每个技能实例分别授权学习、升级和发布。 |
| [SkillCompass](https://github.com/Evol-ai/SkillCompass) | 分开审阅正文合并、个人经验和冲突区域。 |
| [Darwin](https://github.com/alchaincyf/darwin-skill) | 对照变更前后的效果，用可复算的测试辅助人工判断。 |
| [Skill Evolution Manager](https://github.com/galaxygx1983/skill-evolution-manager) | 将结构化经验与作者正文分开保存，使个人优化能够重新生成。 |
| [LangMem](https://github.com/langchain-ai/langmem) | 将获准使用的线索集中整理，再按用户、项目和场景读取经验。 |
| [LangSmith 的上下文管理](https://docs.langchain.com/langsmith/context-engineering-concepts)与[实验比较](https://docs.langchain.com/langsmith/compare-experiment-results) | 绑定版本和用例，逐项检查退化，再决定是否采用。 |
| [Google Research Harness²](https://github.com/google-research/harness2) | 在相同任务上比较新旧策略，区分共同和专属改动。系统使用离线执行器或获准的现有用量记录，不发起多轮模型搜索。 |
| [枪手](https://github.com/shengjidaguai-china/qiangshou-skill) | 参考前后稿分类思路，未复制代码、提示词或学习门槛。用 [Python 标准库](https://docs.python.org/zh-cn/3.12/library/difflib.html) 独立比较已核实来源的文本片段。 |
| [Langfuse](https://github.com/langfuse/langfuse) | 参考按任务和版本比较评测结果的方式。在本机分开处理回放和获准使用的真实数据。 |
| [Mem0](https://github.com/mem0ai/mem0) | 参考分区检索与更新。保留本机结构化摘要，无须安装向量数据库。 |
| [Claude-Mem](https://github.com/thedotmack/claude-mem) | 参考按事件阶段关联线索。真实事件需要单独授权，不引入持续捕获服务。 |
| [Codex 事件协议](https://developers.openai.com/codex/hooks/) | 通过标准输入接收获准事件。只有同一轮的工具结果不足以核实修改者、目标和采用情况。 |

各项目的代码、许可和维护情况以其各自仓库为准。
