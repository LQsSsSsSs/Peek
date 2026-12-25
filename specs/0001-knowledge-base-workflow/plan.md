# 0001 · 实现计划

## 验收标准 → 测试映射

| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_check_flow.py::KnowledgeBaseFilesTests::test_required_knowledge_base_files_and_templates_exist` | 检查五层知识库必备文件、模板占位与总索引链接 |
| AC-2 | `tests/test_check_flow.py::CheckFlowGateTests::test_missing_plan_or_ac_mapping_is_reported` | 缺 plan / AC 未映射必须报错 |
| AC-2 | `tests/test_check_flow.py::CheckFlowGateTests::test_active_spec_requires_existing_test_and_red_evidence` | active 状态缺测试方法或红记录必须报错 |
| AC-2 | `tests/test_check_flow.py::CheckFlowGateTests::test_bad_spec_name_or_status_is_reported` | 目录命名与状态合法性 |
| AC-2 | `tests/test_check_flow.py::CheckFlowGateTests::test_adr_missing_required_sections_is_reported` | ADR 缺“状态/决策”章节必须报错 |
| AC-3 | `tests/test_check_flow.py::CheckFlowGateTests::test_valid_done_spec_passes_gate` | 合法 done spec 通过并返回统计 |
| AC-3 | `tests/test_check_flow.py::CheckFlowGateTests::test_current_repo_passes_gate` | 当前仓库命令行门禁返回 0 |
| AC-4 | `tests/test_check_flow.py::CheckFlowGateTests::test_current_repo_passes_gate` | 全量测试覆盖门禁集成路径 |
| AC-5 | `tests/test_check_flow.py::KnowledgeBaseFilesTests::test_workflow_doc_contains_red_green_gate_and_commands` | 工作流文档必须包含 Red/Green/Refactor、命令与完成定义 |

## 红绿记录

- 红：先写 `tests/test_check_flow.py`，此时 `scripts/check_flow.py` 与知识库文档尚不存在，`unittest` 导入 `scripts.check_flow` 失败（ModuleNotFoundError），确认门禁与文档尚未落地。
- 绿：补齐 `specs/` 模板与说明、`docs/工程/工作流.md`、`docs/决策/` 与 `scripts/check_flow.py` 后，`tests/test_check_flow.py` 与全量 125 个用例通过，`scripts/check_flow.py` 对当前仓库返回 0。

## 实施步骤

1. 写本 spec 与 plan，先固化 AC 和测试映射。
2. 新增 `tests/test_check_flow.py`，覆盖知识库文件、模板、工作流说明、门禁错误路径与当前仓库集成。
3. 运行测试确认红灯。
4. 实现 `scripts/check_flow.py`（仅标准库，支持 `--root` 便于测试）。
5. 补齐 `specs/README.md`、`specs/_template/`、`docs/工程/工作流.md`、`docs/决策/README.md`、ADR 0001–0004，更新 `docs/README.md` 索引。
6. 更新 `AGENTS.md` 与 `docs/架构/系统总览.md` 的测试基线数字，跑 `check_flow.py` 与全量测试，确认全绿并补齐绿记录。

## 风险与回滚

- 风险：门禁过严会拖慢探索性改动。缓解：`draft` 状态允许测试文件尚不存在（只校验映射写法），实现开始时才要求测试存在与红记录。
- 回滚：删除 `specs/0001-knowledge-base-workflow/`、`docs/工程/`、`docs/决策/`、`scripts/check_flow.py`、`tests/test_check_flow.py`，并将 `docs/README.md` 与 `AGENTS.md` 恢复原状即可；不影响应用运行与数据库。

## 文档同步清单

- [x] `specs/README.md` 与模板
- [x] `docs/工程/工作流.md`
- [x] `docs/决策/README.md` 与 ADR 0001–0004
- [x] `docs/README.md` 索引
- [x] `AGENTS.md` 完成定义与测试基线
- [x] `docs/架构/系统总览.md` 当前状态中的测试基线