# AGENTS.md · Peek 项目协作契约

> 本文件是**唯一常驻上下文**。任何 AI 编码助手（Claude Code / Cursor / Trae / Codex / Copilot）在本仓库动手之前必须先读完本文件；其余知识按下方路由表按需读取，不要一次性全读。
>
> 人（维护者）同样适用：这里的规则是给"未来的你"写的。

---

## 1. 这是什么项目

Peek 是一个**只在本机运行**的 AI 圈资讯收纳柜：16 个信源定时抓取 → 去重合并 → 打分分类 → 自动中文译制 → 前端"四只抽屉"浏览 / 搜索 / 收藏 / 生成简报。

- 技术栈：Python 3.11+ · FastAPI · Uvicorn · httpx · feedparser · 标准库 `sqlite3` · 原生 ES Modules 前端（无构建链）
- 进程模型：单进程，只监听 `127.0.0.1:8765`
- 持久化：`data/peek.db`（SQLite WAL），无任何远程存储
- 当前规模：约 4300 行 Python / 约 1900 行前端 / 139 个自动化用例

---

## 2. 不可违背的不变量（Invariants）

违反任何一条，改动直接返工，不接受"这次特殊"。

| 编号 | 不变量 | 为什么 |
|---|---|---|
| I-1 | 只监听 `127.0.0.1`，不引入账号、多租户、云端同步 | 产品承诺"数据只存在你自己电脑上" |
| I-2 | 持久化只用本机 SQLite，禁止远程数据库、埋点、遥测 | 同上；用户可删 `data/peek.db*` 完全回滚 |
| I-3 | 唯一允许的数据外发是"待翻译的标题与摘要文本"；`PEEK_DISABLE_TRANSLATION=1` 必须能彻底关死 | README "翻译与数据外发透明说明"是对用户的书面承诺 |
| I-4 | 不引入前端构建链（Node/Vite/打包），通过启动脚本运行本机服务，断网可浏览已归档内容 | 交付形态是"解压即用" |
| I-5 | 新增运行时依赖必须先在 `docs/决策/` 写 ADR，说明"为什么现有能力不够" | 依赖清单是 4 个包，这是本项目最重要的成本控制 |
| I-6 | SQL 一律参数化，禁止字符串拼接用户输入 | 已有 `escape_like` 等工具，别开新口子 |
| I-7 | 前端插入不可信文本必须走转义，禁止把抓取内容当 HTML 直出 | 信源内容完全不可信 |
| I-8 | 时间一律以 UTC ISO 存库，展示层再转本地时区 | 排序/时间窗全部依赖这一点 |
| I-9 | 自动化测试**绝不联网**：HTTP 全部 mock，时间全部注入 | 11 秒跑完全量测试，是 TDD 能跑起来的前提 |
| I-10 | 抓取必须保持"克制"：标识性 User-Agent、单 Feed 8MB / 160 条上限、GitHub 180s 与 HN 20s 冷却 | 违约会被站点封，且违背本地工具的体面 |

---

## 3. 开工前三步（每次任务都走）

1. **认领规格并建分支**：`specs/` 下有没有对得上的 spec？没有就先建（见 `specs/README.md`），不允许"先写代码回头补文档"。从 `main` 建短生命周期分支（见 `docs/工程/Git规范.md`），默认分支是 `main`。
2. **读对文档**：按第 6 节路由表，只读本任务相关的那 1–2 份。
3. **先写失败测试**：见 `docs/工程/工作流.md` 的 Red 阶段。测试没红过，不许写实现。

---

## 4. 命令

```powershell
# 全量测试（每次改动收尾必跑）
.venv\Scripts\python.exe -m unittest discover -s tests -v

# 单文件 / 单用例（TDD 循环里用这个，快）
.venv\Scripts\python.exe -m unittest tests.test_db -v
.venv\Scripts\python.exe -m unittest tests.test_db.TestDatabase.test_upsert_dedupes_by_canonical_url

# 流程门禁：检查 specs/ 是否合规（缺 plan、AC 没映射到测试会报错）
.venv\Scripts\python.exe scripts\check_flow.py

# 首次克隆后启用仓库内 Git 钩子与提交模板（只需一次）
git config --local core.hooksPath .githooks
git config --local commit.template .gitmessage
git hook run pre-commit

# 本地起服务
.venv\Scripts\python.exe run.py --no-browser --data-dir .\data\dev
```

**永远不要在 `data/peek.db` 上跑实验**：用 `--data-dir` 开独立档案柜（`tests/helpers.py` 已有临时库夹具）。

---

## 5. 目录地图

| 路径 | 职责 | 改动须知 |
|---|---|---|
| `peek/config.py` | 路径、默认设置、时间窗选项、分类顺序 | 只放常量，不放逻辑 |
| `peek/catalog.py` | 16 个信源定义（id / 权重 / 分类倾向 / kind） | 新增信源 = 新 spec + 中文名 + 权重理由 |
| `peek/textutil.py` | URL 规范化、HTML 清洗、指纹、语言识别、分类、标签、热度公式、LIKE 转义 | 纯函数，无 IO；改动必须先在 `test_textutil.py` 体现 |
| `peek/ingest.py` | 抓取：RSS/Atom、HN、GitHub 三种 kind | 网络层只经 `fetch_source`，便于 mock |
| `peek/db.py` | SQLite：SCHEMA、迁移、去重合并、查询、收藏、译文落库、runs/source_status | 改表必须写迁移分支（`_migrate`），不得 DROP |
| `peek/service.py` | `RefreshManager` 刷新状态机、冷却、冷却后保留快照策略、`scheduler_loop` | 状态机改动属于高危区，务必覆盖失败/取消路径 |
| `peek/translate.py` | 译制队列、火山主通道 + MyMemory 回退、退避、失败记录 | 涉及 I-3，改动需 ADR |
| `peek/digest.py` | Markdown 简报生成 | 纯字符串拼装，保持可读 |
| `peek/app.py` | FastAPI 路由、Pydantic 校验、bootstrap 聚合、静态挂载、安全响应头 | 新端点必须同步 `docs/架构/API契约.md` |
| `web/` | `index.html` + `js/app.js` + `css/style.css` + 自托管字体图标 | 无构建链；改视觉先读 `docs/午夜灰主题.md` |
| `scripts/build_seed.py` | 从库导出离线快照 `data/seed.json` | 不得污染原库 |
| `scripts/check_commit_msg.py` | 校验 Conventional Commits 与行为类提交的 `Refs: specs/...` | 改规则先改 Git 规范与 `tests/test_git_workflow.py` |
| `.githooks/` | `pre-commit` 跑流程门禁，`commit-msg` 校验提交信息 | 由 `core.hooksPath` 指向；不绕过、不私改 |
| `docs/工程/Git规范.md` | 分支、提交、钩子、版本标签与回滚规范 | 任何提交/建分支/打标签前先读 |
| `tests/` | 11 个测试文件 + `helpers.py` 夹具 | 每个模块一份，命名对应 |

---

## 6. 文档路由表（改什么之前读什么）

| 你要做的事 | 先读 |
|---|---|
| 任何任务开始 | `specs/README.md` → 对应 spec |
| 加/改数据表、字段、去重规则 | `docs/架构/数据模型.md` |
| 加/改 API 端点、参数校验 | `docs/架构/API契约.md` |
| 改刷新、定时、冷却、后台任务 | `docs/架构/系统总览.md`（运行时模型） |
| 改翻译链路 | `docs/决策/0003-翻译走公开机器翻译接口.md` |
| 改视觉/主题/排版 | `docs/午夜灰主题.md`、`docs/阅读界面与性能验证.md` |
| 想引入新依赖 / 推翻既有技术选型 | `docs/决策/README.md`（先写 ADR，再动代码） |
| 不确定某个词什么意思 | `docs/领域/术语表.md` |
| 写测试不知道放哪、怎么写 | `docs/工程/工作流.md` 第 3 节 |
| 建分支、写提交信息、配钩子、打版本标签、回滚 | `docs/工程/Git规范.md` |
| 交接 / 复盘 / 追溯"当初为什么这么定" | `docs/评审记录.md`、`docs/决策/` |

---

## 7. 完成定义（Definition of Done）

一次改动只有同时满足以下 7 条才算完成：

- [ ] 有对应 spec，且 spec 里每条 `AC-n` 都能在 `plan.md` 找到对应用例，用例已实现并通过
- [ ] 提交序列体现**先红后绿**（失败测试的报错信息，或至少在 PR/记录里贴过一次红）
- [ ] `scripts/check_flow.py` 通过，未使用 `--no-verify` 绕过钩子（紧急情况已在提交正文说明）
- [ ] 全量用例通过（当前基线 139 个，只增不减；减少必须说明原因）
- [ ] 受影响文档已同步：`数据模型` / `API契约` / `术语表` / `系统总览`
- [ ] 若产生新的技术取舍，`docs/决策/` 下已新增 ADR，并在 spec 中链接
- [ ] 提交信息符合 `docs/工程/Git规范.md`：Conventional Commits 标题，行为类提交带 `Refs: specs/NNNN-slug`

---

## 8. 语气与写作

- 文档用中文，代码注释用中文，标识符用英文。
- 不写"赋能""闭环""抓手"这类词；写事实、写数字、写理由。
- 不确定就写"待确认"，并在 spec 的「待确认问题」里列出来 —— 假装确定比不知道更贵。

推送 main 前运行 `.venv\Scripts\python.exe scripts\verify.py`。改前端先读 docs/工程/设计与性能.md。
