---
id: 0002
title: 初始化 Git 仓库并建立长期开发规范与本地钩子
status: done
created: 2026-12-25
updated: 2026-12-25
---

# 0002 · 初始化 Git 仓库并建立长期开发规范与本地钩子

## 背景

Peek 之前没有版本控制仓库，后续要长期按 SDD/TDD 迭代，需要把「规格 → 测试 → 提交 → 门禁」固化成仓库级规范。仅靠口头约定无法防止提交信息随意、行为改动脱离 spec、运行时数据或虚拟环境误入版本库。

## 目标

- 用 `git init -b main` 建立本地仓库，提交一份干净的工程基线。
- 以 trunk-based 方式使用短生命周期分支；用 Conventional Commits + `Refs: specs/NNNN-slug` 把提交与规格关联。
- 用版本库内的 `.githooks/` 提供 `pre-commit`（跑 `check_flow.py`）与 `commit-msg`（校验提交信息）钩子，并把 `core.hooksPath` 指向它。
- 用 `.gitignore` 与 `.gitattributes` 保证运行时数据、虚拟环境、缓存不入库，文本换行稳定。
- 新增 `docs/工程/Git规范.md` 并接入知识库索引、`AGENTS.md` 路由和流程门禁。

## 非目标

- 不创建远程仓库、不推送、不配置 CI、不引入 pre-commit 等第三方依赖。
- 不改变 Peek 的运行时功能、数据库结构或现有 11 个不变量。
- 不要求单机开发者走繁重审批流；规范以「本地可执行、可验证」为准。

## 验收标准

- **AC-1**：仓库已初始化为 `main` 分支，本地配置 `core.hooksPath=.githooks` 与提交模板，`.venv/`、`data/peek.db*`、`data/dev/` 等运行时文件被忽略且不入库。
- **AC-2**：`docs/工程/Git规范.md` 说明分支模型、提交规范、钩子与质量门禁、版本标签、回滚、禁止入库项和远程/CI 演进，并在 `docs/README.md` 与 `AGENTS.md` 中被索引。
- **AC-3**：`scripts/check_commit_msg.py`、`.githooks/pre-commit`、`.githooks/commit-msg`、`.gitattributes`、`.gitignore`、`.gitmessage` 落地并与规范一致。
- **AC-4**：`tests/test_git_workflow.py` 覆盖提交信息校验、钩子/属性配置、规范文档与门禁集成；`scripts/check_flow.py` 通过，全量测试全绿。
- **AC-5**：仓库存在首个基线提交，提交信息通过 `commit-msg` 钩子校验，提交后工作区干净且未跟踪运行时文件。

## 边界与不变量

- 遵循 `AGENTS.md` 的 I-1 至 I-10：不新增运行时依赖、测试不联网、不修改 `data/peek.db`。
- 钩子只依赖仓库内 `.venv` 或系统 Python 与标准库，不联网、不安装包。
- 全局 Git 身份已配置（当前用户），本仓库不重复写入个人身份；只写仓库级配置。

## 待确认问题

- 暂无。远程托管平台与 CI 方案等需要时另立 spec 与 ADR。

## 关联文档 / ADR

- `docs/工程/Git规范.md`：Git 分支、提交、钩子、版本与回滚规范
- `docs/工程/工作流.md`：SDD/TDD 执行手册
- `AGENTS.md`：项目唯一常驻上下文与完成定义
- `docs/README.md`：五层知识库总索引