---
id: 0001
title: 搭建同仓库知识库与 SDD/TDD 流程门禁
status: done
created: 2026-12-25
updated: 2026-12-25
---

# 0001 · 搭建同仓库知识库与 SDD/TDD 流程门禁

## 背景

Peek 已有 `AGENTS.md`、产品/领域/架构文档和评审记录，但 `docs/README.md` 指向的 `specs/`、`docs/工程/工作流.md`、`docs/决策/` 与 `scripts/check_flow.py` 尚未落地。长期开发时，如果没有强制的规格入口、验收标准到测试的映射和门禁，SDD/TDD 很容易退化成口头约定。

## 目标

- 补齐五层知识库中缺失的 L1（规格）、L3（决策）和工程工作流文档，并让索引全部可解析。
- 提供零依赖的本地流程门禁 `scripts/check_flow.py`：检查知识库必备文件、spec 目录/状态、AC 到测试的映射、active/done 的红绿证据以及 ADR 必需章节。
- 用自动化测试固定知识库结构和门禁行为，之后每次开发都按 Red → Green → Refactor → 文档同步 → 门禁执行。

## 非目标

- 不引入外部知识库平台、文档生成器、CI 服务或新的 Python 依赖。
- 不修改 Peek 的运行时行为、数据库结构、API 契约或抓取/翻译逻辑。
- 不为已经交付的历史功能补写流水账式 spec；历史决策由 `docs/决策/` 和现有测试承接。

## 验收标准

- **AC-1**：知识库必备文件全部存在，包含 `specs/README.md`、规格模板、`docs/工程/工作流.md`、`docs/决策/README.md` 及 ADR 0001–0004，且 `docs/README.md` 索引可找到它们。
- **AC-2**：`scripts/check_flow.py` 能拦住以下错误并给出中文原因：缺少 spec/plan、AC 未映射到测试、active/done 引用的测试不存在、active/done 缺少红/绿证据、spec 目录命名或状态非法、ADR 缺少“状态”或“决策”章节。
- **AC-3**：`scripts/check_flow.py` 对当前仓库返回 0 并输出 spec/ADR 统计；错误输入返回非 0，便于作为本地开发与 AI 协作的统一门禁。
- **AC-4**：知识库与门禁均有自动化测试覆盖（新增 `tests/test_check_flow.py`），全量测试保持全绿。
- **AC-5**：`docs/工程/工作流.md` 给出可执行的 8 阶段工作流、标准命令、完成定义和 AI 协作提示，后续开发可以直接照做。

## 边界与不变量

- 遵循 `AGENTS.md` 的 I-1 至 I-10：只在本机运行、只存 SQLite、测试不联网、不引入前端构建链、不增加运行时依赖。
- 门禁脚本只用 Python 标准库；不修改 `data/peek.db`，测试全部在临时目录进行。
- 历史文档只做追加或同步校正，不删除既有评审记录与 ADR。

## 待确认问题

- 无。后续如果要接入 GitHub Actions 或 pre-commit，再单独建 spec 与 ADR。

## 关联文档 / ADR

- `AGENTS.md`：流程与不变量入口
- `docs/README.md`：五层知识库总索引
- `docs/工程/工作流.md`：SDD + TDD 的 8 阶段执行手册
- `docs/决策/0004-知识库与流程门禁同仓库.md`：本决策记录