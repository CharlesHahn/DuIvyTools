# Skills

技能名为 `duivytools-skills`，仓库内目录为 `skills/duivytools-skills`。它是 DuIvyTools 专用 agent skill，描述 `dit` 命令、绘图引擎和常见工作流，随 DIT 版本维护，目标版本为 **DuIvyTools v0.7.x**。

技能内容：

- `SKILL.md` - 命令总览、核心概念、绘图引擎与常用工作流
- `references/commands-reference.md` - 完整命令参数
- `references/examples.md` - 实际使用场景示例

## 安装

把 `skills/duivytools-skills` 整个目录复制到 Agent 的技能目录。

Claude Code：

```bash
mkdir -p ~/.claude/skills
cp -r skills/duivytools-skills ~/.claude/skills/duivytools-skills
```

iFlow CLI：

```bash
mkdir -p ~/.iflow/skills
cp -r skills/duivytools-skills ~/.iflow/skills/duivytools-skills
```

安装后目录结构应为：

```text
~/.claude/skills/duivytools-skills/SKILL.md
~/.iflow/skills/duivytools-skills/SKILL.md
```

## 范围说明

本目录**只**包含 DIT 专用 skill，不包含 `gromacs-skills`、`gromacs-protein-analysis`、`duivyprocedures-skills`（DIP）。这三个 skill 仍维护在独立的 `DuIvySkills` 仓库，避免与 DIT 的版本和授权混淆。

## 版本更新

DIT 升级后，skill 中的命令和参数可能滞后。使用前先运行 `dit <command> -h` 获取当前版本最准确的参数，再按需更新 `skills/duivytools-skills`。
