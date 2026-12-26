# Peek 规格说明（specs/）

`specs/` 是 SDD（Spec-Driven Development，规格驱动开发）的入口：**先写清楚要做什么和怎么验收，再写代码**。代码回答“怎么做的”，规格回答“为什么做、做到什么算完成”。

## 一、什么时候必须建 spec

除下面两类轻量改动的例外，任何改动都要先建 spec：

- 只改错别字、排版、注释，不改变行为与文档事实；
- 只新增/更新 `docs/评审记录.md` 这类只追加档案。

以下情况**必须**建 spec：新功能、Bug 修复（至少一条回归 AC）、重构、数据表/API 变化、依赖/脚本/启动流程变化、视觉或交互规则变化、隐私/安全边界变化。

历史已交付功能没有补写流水账 spec；它们由 `docs/产品/`、`docs/架构/`、`docs/决策/` 和 `tests/` 承接。从 2026-12-25 起，新改动一律走本目录。

## 二、目录与命名

```text
specs/
├── README.md                 # 本文件
├── _template/                # 模板目录（不参与门禁校验，不要改名为数字开头）
│   ├── spec.md
│   └── plan.md
└── NNNN-english-slug/        # 一个独立可交付的改动一个目录
    ├── spec.md               # 需求、AC、边界、待确认问题
    └── plan.md               # AC → 测试映射、红绿记录、实施步骤、文档同步清单
```

- `NNNN`：四位递增编号（`0001`、`0002`…），全局唯一，不复用。
- `english-slug`：小写英文、数字与连字符，例如 `0002-rss-source-cache`。
- 目录名必须匹配 `^\d{4}-[a-z0-9]+(?:-[a-z0-9]+)*$`，否则 `scripts/check_flow.py` 报错。
- 一个 spec 只做一件可独立验收的事。需求变化时更新原 spec 或新建 spec 并在旧 spec 标注 `superseded`。

## 三、状态机

| 状态 | 含义 | 门禁要求 |
|---|---|---|
| `draft` | 想法/方案讨论中，AC 已经写出 | `spec.md` 与 `plan.md` 必须存在；每条 AC 在 plan 里要有格式合法的测试引用；引用的测试文件此时可以尚未创建 |
| `active` | 已进入实现，正在 Red → Green | 上一条 + 每条 AC 引用的测试文件/测试方法必须真实存在 + plan 里必须有非占位的 `- 红：` 记录 |
| `done` | 已实现、测试全绿、文档同步完成 | 上一条 + plan 里必须有非占位的 `- 绿：` 记录 + 全量测试通过 + `check_flow.py` 通过 |
| `superseded` | 被新 spec 取代，仅作历史存档 | 保留 spec.md 与 plan.md；不再要求测试存在与红绿证据 |

状态写在 `spec.md` 开头的 front matter 中，不要只写在正文。

## 四、`spec.md` 写法

开头必须是：

```yaml
---
id: 0002
title: 一句话标题
status: draft
created: 2026-12-25
updated: 2026-12-25
---
```

- `id` 必须与目录 `NNNN` 一致；日期用 `YYYY-MM-DD`。
- 正文必须包含：`## 背景`、`## 目标`、`## 非目标`、`## 验收标准`、`## 边界与不变量`、`## 待确认问题`、`## 关联文档 / ADR`。
- 验收标准写成 `- **AC-1**：...`，编号从 1 连续递增，不跳号；每条 AC 必须可观察、可测试。
- 不确定的事写进「待确认问题」，不要假装确定；不要写“优化体验”“更智能”这类不可验证的 AC。

## 五、`plan.md` 写法

必须包含 `## 验收标准 → 测试映射` 表格：

```markdown
| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_db.py::TranslationStorageTests::test_save_translation_rejects_stale_snapshot` | 验证过期译文不会覆盖新内容 |
```

- 测试引用固定格式：`tests/test_xxx.py::TestClass::test_method`；顶层测试函数可写 `tests/test_xxx.py::test_func`。必须定位到测试方法，不能只写文件名。
- 一个 AC 可以对应多个测试，用多行表格列出。
- `## 红绿记录` 必须写两行（`active` 至少写红，`done` 红绿都写）：
  - `- 红：命令 + 失败断言摘要`
  - `- 绿：全量测试结果 + 耗时`
- 另外保留实施步骤、风险与回滚、文档同步清单，方便中断后继续，也方便 AI 协作者接手。

## 六、标准流程

1. 复制 `specs/_template/` 到 `specs/NNNN-english-slug/`，把 `status` 设为 `draft`，写清 AC。
2. 写 `plan.md` 的 AC → 测试映射与实施步骤。
3. 把 `status` 改为 `active`，**先写失败测试**并运行，确认红灯后把失败信息记入 `- 红：`。
4. 最小实现让新测试通过，再运行全量测试；重构时保持全绿。
5. 同步受影响的 L2 文档（`数据模型` / `API契约` / `术语表` / `系统总览` / `产品`），有新取舍就写 `docs/决策/NNNN-*.md`。
6. 填 `- 绿：`，把 `status` 改为 `done`，运行门禁：

```powershell
.venv\Scripts\python.exe scripts\check_flow.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

完整的阶段说明、完成定义和 AI 协作模板见 [`docs/工程/工作流.md`](../docs/工程/工作流.md)。

## 七、`scripts/check_flow.py` 检查什么

- 知识库必备文件是否齐全（`AGENTS.md`、`docs/README.md`、产品/领域/架构/工程/决策文档、`specs/README.md` 与模板）。
- 每个 spec 目录：命名、编号唯一、`spec.md`/`plan.md` 存在、front matter 字段与日期、状态是否合法、AC 编号是否连续。
- `plan.md` 是否为每条 AC 提供测试引用；`active`/`done` 时测试文件与测试方法是否真的存在；`active` 是否有红记录；`done` 是否有绿记录。
- `docs/决策/NNNN-*.md` 是否包含 `## 状态` 与 `## 决策` 章节。

脚本只用标准库，不联网、不修改文件，支持 `--root <目录>` 便于在临时仓库里测试门禁本身。门禁通过返回 0，任何错误返回 1 并逐条打印中文原因。

## 八、当前 specs

| 编号 | 目录 | 状态 | 说明 |
|---|---|---|---|
| 0001 | [0001-knowledge-base-workflow](0001-knowledge-base-workflow/spec.md) · [计划](0001-knowledge-base-workflow/plan.md) | done | 搭建同仓库知识库与 SDD/TDD 流程门禁 |
| 0002 | [0002-git-workflow-and-hooks](0002-git-workflow-and-hooks/spec.md) · [计划](0002-git-workflow-and-hooks/plan.md) | done | Git 钩子与初始化 |
| 0003 | [0003-delivery](0003-delivery/spec.md) · [计划](0003-delivery/plan.md) | done | 分支兼容、统一门禁与远程 |
| 0004 | [0004-local-snapshot](0004-local-snapshot/spec.md) · [计划](0004-local-snapshot/plan.md) | done | 离线手动备份恢复 |
| 0005 | [0005-ui-regression](0005-ui-regression/spec.md) · [计划](0005-ui-regression/plan.md) | done | 浏览器回归与设计预算 |
| 0006 | [知识库导航](0006-knowledge-navigation/spec.md) · [计划](0006-knowledge-navigation/plan.md) | done | 精简入口并验证离线链接 |
| 0007 | [仓库展示](0007-readme/spec.md) · [计划](0007-readme/plan.md) | done | GitHub 首页与示例截图 |
