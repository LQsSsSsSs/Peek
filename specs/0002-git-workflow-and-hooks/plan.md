# 0002 · 实现计划

## 验收标准 → 测试映射

| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_git_workflow.py::GitRepositoryTests::test_repo_initialized_with_main_hooks_and_ignored_runtime_data` | 校验 main 分支、hooksPath、被忽略的运行时文件与未入库路径 |
| AC-2 | `tests/test_git_workflow.py::GitWorkflowDocsTests::test_git_workflow_doc_and_indexes_cover_rules` | 校验 Git 规范关键条款及 docs/AGENTS 索引 |
| AC-3 | `tests/test_git_workflow.py::CommitMessageTests::test_accepts_feature_commit_with_spec_ref` | 校验合法行为类提交 |
| AC-3 | `tests/test_git_workflow.py::CommitMessageTests::test_rejects_bad_header_type_or_length` | 校验非法 type / 摘要 / 超长标题 |
| AC-3 | `tests/test_git_workflow.py::CommitMessageTests::test_behavior_commit_requires_spec_ref_while_chore_does_not` | 行为类强制 spec 引用，chore 不强制 |
| AC-3 | `tests/test_git_workflow.py::GitWorkflowFilesTests::test_hooks_attributes_and_gitignore_configured` | 校验钩子脚本、属性和忽略规则 |
| AC-4 | `tests/test_git_workflow.py::GitWorkflowDocsTests::test_git_workflow_is_part_of_flow_gate` | 校验规范已纳入流程门禁且当前仓库通过 |
| AC-5 | `tests/test_git_workflow.py::GitRepositoryTests::test_repo_initialized_with_main_hooks_and_ignored_runtime_data` | 测试覆盖仓库初始化与不入库约束，基线提交与干净工作区在收尾命令中验证 |

## 红绿记录

- 红：`tests/test_git_workflow.py` 与 spec/plan 写入后运行 `tests.test_git_workflow`，因 `scripts/check_commit_msg.py` 尚不存在报 `ModuleNotFoundError: No module named 'scripts.check_commit_msg'`；补齐脚本与文档后仅仓库初始化用例失败：`fatal: not a git repository (or any of the parent directories): .git`。
- 绿：实现 `scripts/check_commit_msg.py`、`.githooks/`、`.gitattributes`、`.gitmessage`、`docs/工程/Git规范.md` 并更新索引与门禁后，执行 `git init -b main` 与本地配置；`tests/test_git_workflow.py` 7 个用例通过，全量 132 个用例通过（13.600s），`scripts/check_flow.py` 输出“流程门禁通过：2 个 spec（active 1 / done 1），4 个 ADR。”，基线提交通过本地 `pre-commit` / `commit-msg` 钩子校验。

## 实施步骤

1. 新建 spec 与 plan，固化 AC 与测试映射。
2. 编写 `tests/test_git_workflow.py` 并运行确认红灯。
3. 实现 `scripts/check_commit_msg.py`、`.githooks/`、`.gitmessage`、`.gitattributes`，补充 `.gitignore`。
4. 编写 `docs/工程/Git规范.md`，更新 `docs/README.md`、`AGENTS.md`、`scripts/check_flow.py` 与相关测试/文档中的门禁与测试基线。
5. 初始化 Git 仓库（main）、配置本地 hooksPath 与提交模板，运行门禁与全量测试，补齐绿记录。
6. 提交基线 commit，确认钩子生效、未入库运行时文件、工作区干净。

## 风险与回滚

- 风险：Git for Windows 下钩子脚本不可执行。缓解：使用 POSIX `sh` 脚本并在仓库内定位 `.venv/Scripts/python.exe`，提交前用 `git hook run` 与实际 commit 验证。
- 风险：`pre-commit` 门禁阻塞紧急提交。缓解：允许在明确记录原因时使用 `git commit --no-verify`，但不得把绕过当作常态；远程 CI 接入后再设强制检查。
- 回滚：删除 `.githooks/`、`.gitmessage`、`.gitattributes`、`scripts/check_commit_msg.py`、`tests/test_git_workflow.py`、`docs/工程/Git规范.md`，恢复 `.gitignore`、`AGENTS.md`、`docs/README.md`、`scripts/check_flow.py` 与 spec/plan，并执行 `git config --local --unset core.hooksPath` 与 `git config --local --unset commit.template`。删除 `.git/` 可彻底回到无版本控制状态（仅在明确需要时执行）。

## 文档同步清单

- [x] `docs/工程/Git规范.md`
- [x] `docs/README.md` 索引
- [x] `AGENTS.md` 路由、命令与完成定义
- [x] `scripts/check_flow.py` 必备文件
- [x] `README.md` 与 `docs/架构/系统总览.md` 测试基线