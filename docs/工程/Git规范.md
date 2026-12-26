# Git 规范（Trunk-Based + Conventional Commits + 本地质量门禁）

> 这份规范是 `docs/工程/工作流.md` 的版本控制落地部分。目标：单机长期开发也能让每次提交都能回溯到 spec、验收标准和测试，产品运行不依赖 GitHub，交付验证使用本机浏览器。

## 1. 仓库初始化与本地配置

从零新建仓库时在仓库根目录执行：

```powershell
git init -b main
git config --local core.hooksPath .githooks
git config --local commit.template .gitmessage
```

已有克隆仓库（或已执行过 `git init`）时，无需再次 `git init`，只需启用本地钩子与提交模板：

```powershell
git config --local core.hooksPath .githooks
git config --local commit.template .gitmessage
git hook run pre-commit
```

- 默认分支固定为 `main`；不再使用 `master`。
- `core.hooksPath` 指向版本库内的 `.githooks/`，钩子脚本随仓库走，不依赖全局安装。
- 提交身份沿用全局 `user.name` / `user.email`，不在仓库内重复写入个人身份。
- 查看本地配置：`git config --local --list`。

## 2. 分支模型（Trunk-Based）

| 场景 | 分支 | 说明 |
|---|---|---|
| 主干 | `main` | 始终保持门禁通过、测试全绿；任何时刻可运行 |
| 新需求 / 行为改动 | `feat/NNNN-slug` | 例如 `feat/0002-git-workflow-and-hooks`，对应 `specs/NNNN-slug` |
| 缺陷修复 | `fix/NNNN-slug` | 行为类修复；根因与回归测试写进提交正文 |
| 纯文档 / 工程杂务 | `docs/...`、`chore/...` | 可短生命周期分支，也可直接提交到 `main` |

执行节奏：

1. 从 `main` 建短生命周期分支（不超过几天）。
2. 按 spec 先写失败测试 → 实现 → 全绿 → 同步文档。
3. 用 `git merge --no-ff <branch>` 合并回 `main`，保留「红 → 绿」提交脉络；合并后删除分支。
4. 不允许对已推送的 `main` 做 `git push --force` 或重写历史；本地未推送的提交在确认前可用 `git commit --amend` 修正。

## 3. 提交信息规范（Conventional Commits）

标题格式：

```text
<type>(<scope>): <中文摘要>
```

- `type` 只允许：`feat`、`fix`、`docs`、`refactor`、`test`、`chore`、`perf`、`build`、`ci`、`revert`。
- `scope` 可选，使用小写英文/数字/连字符，例如 `git`、`db`、`translate`、`web`。
- 摘要写中文、不少于 2 个字符；标题整体不超过 72 个字符；破坏性变更可用 `feat!:` / `feat(api)!:` 标注。
- 正文说明「为什么改、改了什么、影响面」；测试结果和红绿证据可写正文或 `plan.md`。
- **行为类提交**（`feat`、`fix`、`refactor`、`perf`）以及任何带 `!` 的破坏性变更，正文必须有一行：

```text
Refs: specs/NNNN-slug
```

示例：

```text
test(git): 先写提交信息校验失败用例

Refs: specs/0002-git-workflow-and-hooks
```

```text
feat(git): 添加提交信息校验与本地钩子

实现 Conventional Commits 校验与 pre-commit 流程门禁。

Refs: specs/0002-git-workflow-and-hooks
```

```text
docs(git): 补充 Git 规范说明

Refs: specs/0002-git-workflow-and-hooks
```

允许的例外：`git merge` 自动生成的 `Merge ...` 消息、`git revert` 自动生成的 `Revert "..."` 消息不套用人工标题格式。

## 4. 本地钩子与质量门禁（Git Hooks / Quality Gate）

仓库内提供两只 POSIX `sh` 钩子，自动定位 `.venv/Scripts/python.exe`（Linux/macOS 用 `.venv/bin/python`）：

| 钩子 | 动作 | 失败后果 |
|---|---|---|
| `.githooks/pre-commit` | 运行 `scripts/check_flow.py`，检查知识库、spec、AC 映射、红绿证据与 ADR 格式 | 禁止生成提交 |
| `.githooks/commit-msg` | 运行 `scripts/check_commit_msg.py`，校验标题格式、长度与行为类提交的 `Refs: specs/...` | 禁止生成提交 |

提交前的人工必做项：

```powershell
.venv\Scripts\python.exe scripts\check_flow.py
.venv\Scripts\python.exe -m unittest discover -s tests -v
git diff --cached --stat
```

- 不鼓励使用 `git commit --no-verify`；确需绕过时必须在提交正文写明原因，并在下一次提交前补跑门禁与全量测试。
- 钩子校验失败时先修问题，不修改钩子绕过；要调整规则先更新 spec、测试与本文档。
- 手动触发钩子：`git hook run pre-commit`、`git hook run commit-msg -- <消息文件>`。

## 5. 禁止入库的内容

`.gitignore` 已覆盖以下内容，提交前用 `git status --short` 和 `git diff --cached --stat` 复核：

- `.venv/` 虚拟环境与任何本机解释器路径；
- `data/peek.db`、`data/peek.db-wal`、`data/peek.db-shm`（个人资讯库，含阅读数据）与 `data/dev/` 实验库；
- `__pycache__/`、`*.pyc`、`.cache/`、`.pytest_cache/`、`docs/_tmp/`、`*.log`；
- 任何密钥、Token、Cookie、个人身份信息；需要配置时用环境变量（如 `VOLC_ACCESS_TOKEN`）并在 README 说明；
- 大体积临时文件、抓取缓存、未脱敏截图。

`.gitattributes` 统一文本换行为 LF，`.bat/.cmd/.ps1` 保持 CRLF，PNG/JPG/ICO 按二进制处理，避免 Windows 与 Linux 间整文件 diff。

## 6. 版本与发布（语义化版本）

- 版本号遵循语义化版本 `MAJOR.MINOR.PATCH`：
  - `MAJOR`：破坏性变更（数据库迁移不兼容、API 契约破坏、配置不兼容）；
  - `MINOR`：向后兼容的新功能（新增信源、分类、翻译通道等）；
  - `PATCH`：向后兼容的缺陷修复、文档与小优化。
- 发布时创建带注释标签，并同步更新 README 的变更说明：

```powershell
git tag -a v1.0.0 -m "Peek 1.0.0 本地资讯收纳柜"
git tag --list
```

- origin 指向 https://github.com/LQsSsSsSs/Peek.git，标签另行推送。需要远端备份或 CI 时先立 spec 与 ADR，再启用分支保护与必需检查。
- 回滚优先用 `git revert <commit>` 生成反向提交，保留历史可追溯；不要对 `main` 做 `reset --hard` 强推。数据文件不在版本控制内，数据库备份由用户自行负责。

## 7. AI 编码助手的提交流程

1. 读 `AGENTS.md` → 对应 `specs/NNNN-slug/spec.md` 与 `plan.md` → 按路由表读 1–2 份相关文档。
2. 从 `main` 建分支（或确认当前在短生命周期分支），禁止在未确认时改写已有提交历史。
3. 先写失败测试并确认红灯；把红灯报错关键行写入 `plan.md` 的红记录。
4. 实现后跑门禁与全量测试，把结果写入 `plan.md` 的绿记录与文档同步清单。
5. 提交时按第 3 节写标题与正文；行为类提交必须带 `Refs: specs/NNNN-slug`；建议把测试红、实现绿拆成两个提交。
6. 合并回 `main` 前确认：`check_flow.py` 通过、全量测试通过、工作区没有未提交改动、未把运行时数据或密钥加入暂存区。

## 8. 演进原则

- 这份规范本身受 SDD 约束：改规则先建 spec、补 `tests/test_git_workflow.py` 失败用例，再改 `scripts/check_commit_msg.py`、`.githooks/` 与本文档。
- 不引入第三方提交校验框架（如 commitlint、pre-commit），因为当前本地单机场景用标准库脚本 + 原生 Git 钩子即可覆盖，避免新增 Node/Python 依赖；若要引入，先写 ADR 说明现有能力为何不够。
- 远端 CI、签名提交、分支保护等能力当前未启用，等出现多人协作或跨机需求时再按 ADR 评估。

## 主干推送
pre-push 仅允许当前干净 HEAD 推送到 main，并执行 scripts/verify.py。commit-msg 对所有规范引用检查 spec.md 是否存在。克隆后仍需启用本地钩子。分支测试验证 main 引用存在，不要求当前检出 main。本地门禁不能替代远端保护。
