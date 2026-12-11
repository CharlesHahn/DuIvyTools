# Skills

技能名为 `duivytools-skills`，仓库内目录为 `skills/duivytools-skills`。它是 DuIvyTools 专用 agent skill，描述 `dit` 命令、绘图引擎和常见工作流，随 DIT 版本维护，目标版本为 **DuIvyTools v0.7.x**。

技能内容：

- `SKILL.md` - 信息优先级、DIT 替代边界、输入/目标决策路径、执行前检查、执行后验证、命令速查与常见误用
- `references/commands-reference.md` - 逐命令契约：输入、最小调用、关键参数、输出/引擎限制、易错点
- `references/examples.md` - 按真实场景组织的正确示例与错误对照
- `evals/evals.json` - 行为评估 prompt（选列、矩阵、单位换算、引擎选择、全列 vs 指定列），以及 help 优先、禁止自写解析/绘图、DIT 无能力时先询问的过程评估

`SKILL.md` 只负责“怎么选、怎么验证”，完整参数和端到端写法放在 references；读哪个文件由主文件的“参考文件何时读”决定。开头的“信息优先级”和“不要替代 DIT”是硬规则：先查已安装版本的 help，DIT 能做的事不另写解析/绘图脚本，没有对应能力时先询问用户。`evals/evals.json` 遵循 skill-creator 的 `skill_name`/`evals` 结构，供维护者运行 with-skill/baseline 评估，不在本仓库自动执行。

## 安装

`DuIvyTools` 的 wheel 内置本技能。安装 DIT 后，用 `dit skills install` 把技能装到**当前项目**：

```bash
pip install DuIvyTools
dit skills install
```

安装目标为当前项目的 `.agents/skills/duivytools-skills/`：

```text
.agents/skills/duivytools-skills/
├── SKILL.md
└── references/
```

`evals/` 不会安装。命令默认拒绝覆盖已存在的目录，需要覆盖时加 `--force`；`--project PATH` 可指定其他项目。它不会写入用户主目录，skill 只属于该项目，也不会影响其他项目。

源码 checkout 或不想用命令时，可手动复制作为 fallback：

```bash
mkdir -p .agents/skills
cp -r skills/duivytools-skills .agents/skills/duivytools-skills
```

手动复制时要保留整个目录；`SKILL.md` 依赖同目录下的 `references/`，不要只复制单个文件。

## 范围说明

本目录**只**包含 DIT 专用 skill，不包含 `gromacs-skills`、`gromacs-protein-analysis`、`duivyprocedures-skills`（DIP）。这三个 skill 仍维护在独立的 `DuIvySkills` 仓库，避免与 DIT 的版本和授权混淆。

## 版本更新

DIT 升级后，skill 中的命令和参数可能滞后。使用前先运行 `dit <command> -h` 获取当前版本最准确的参数，再按需更新 `skills/duivytools-skills`。
