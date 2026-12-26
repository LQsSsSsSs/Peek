# Peek · AI 圈情报收纳柜

> 给 AI 圈自媒体用的「最新信息报」：打开就有一份已经自动归档好的选题库。  
> 通用大模型、AI 工具、GitHub 开源热度项目、行业方向，每天自动收进四只抽屉；每条自动生成**中文标题与中文概述**，同时保留原文标题、原文摘要与原文链接供核对，数据只存在你自己的电脑上。

**版本 1.0.0（含中文译制增量）** · 仅本机运行（`127.0.0.1`） · Python 3.11+ · 黑白灰复古像素 × Apple 式克制留白 · 默认跟随系统深浅色

**阅读界面更新**　首页直接展示资讯。每页 24 条，点标题查看完整摘要、原题和来源。搜索、分类与收藏均可生成对应范围的简报。参见[阅读界面与性能验证](docs/阅读界面与性能验证.md)。下方旧版截图保留作设计记录。

---

## 一、先看这里：30 秒启动

### 方式 A：一键脚本（推荐）

- **Windows**：双击项目根目录的 `start.bat`。
- **macOS / Linux**：在终端进入项目目录执行：

```bash
./start.sh
# 如果压缩包解压后丢失了可执行位，执行：chmod +x start.sh && ./start.sh
```

脚本会自动检查 Python 版本（**需要 3.11 或更高**）、在项目目录内创建虚拟环境 `.venv`、仅在首次运行或 `requirements.txt` 变化时安装依赖，然后启动服务并自动打开浏览器 `http://127.0.0.1:8765/`。首次安装依赖需要联网，之后打开只需要联网同步资讯。

**`start.bat` 的环境隔离**（已在 Windows 本机实测）：

- 解释器按 `py -3` → `PATH` 中的 `python` / `python3` 顺序查找，自动跳过 Microsoft Store 占位别名和临时沙箱运行时；只借用本机已安装的 Python 3.11+ 来创建项目内 `.venv`，**不会安装或升级系统 Python，也不改 PATH 和注册表**。
- `.venv` 强制 `include-system-site-packages = false`，启动时会校验它确实属于本项目；运行进程设置 `PYTHONNOUSERSITE=1` 并清空 `PYTHONPATH` / `PYTHONHOME`，不会加载 Anaconda 基础环境或用户目录里的第三方包。
- 依赖只装入项目内 `.venv\Lib\site-packages`；pip 强制 `PIP_REQUIRE_VIRTUALENV=1`，使用 `--no-cache-dir --only-binary=:all:`，不写系统 Python、不在 `%LOCALAPPDATA%\pip` 留缓存、不触发源码编译。
- 依赖指纹 `.venv\.peek-deps.sha`、数据库 `data\peek.db*` 全部位于项目目录；设置 `PYTHONDONTWRITEBYTECODE=1` 避免在源码目录生成 `__pycache__`。删除 `.venv` 只会重置本项目的运行环境，重新运行 `start.bat` 即可重建。

### 方式 B：手动启动

```bash
# 进入 Peek 目录后
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

常用参数：

```bash
python run.py --no-browser         # 不自动打开浏览器
python run.py --port 9000          # 指定端口（默认 8765；被占用会自动尝试后续端口）
python run.py --data-dir ./my-peek # 指定数据目录（默认 ./data/，隔离多份档案柜）
```

按 `Ctrl+C` 或关闭终端窗口即可退出。如果端口上已经有一个 Peek 在运行，启动脚本会直接打开它，不会重复启动后台抓取。

### 数据放在哪

- 默认本机数据库：`Peek/data/peek.db`（SQLite，WAL 模式，自动产生 `-wal`/`-shm` 文件）；中文标题 `title_zh`、中文概述 `summary_zh` 与译制状态也缓存于此，同一条只译一次。
- 内置离线快照：`Peek/data/seed.json`（204 条，首次打开且尚未联网同步时展示；成功后自动替换为实时内容，未收藏的快照会被清理）。
- 没有任何云服务、账号系统、埋点或远程数据库；删除 `data/peek.db*` 即恢复为首次打开状态（会重新导入内置快照）。
- **翻译与数据外发透明说明**：自动中文译制会把**待翻译的标题与摘要文本**发送到公开机器翻译接口（主：火山翻译网页接口 `translate.volcengine.com`；备：MyMemory 公共 API `api.mymemory.translated.net`），不会发送本机路径、账号、收藏状态或整个数据库；译文只写回本机 SQLite。设置 `PEEK_DISABLE_TRANSLATION=1` 可完全禁用后台翻译与任何外发翻译请求（已有译文仍可显示；新条目保留原文阅读）。外部翻译服务不可用时，抓取、归档与原文展示不受影响，未完成条目会退避重试或在设置里手动“补译未完成条目”。

---

## 二、怎么做验证

### 1. 自动化测试（139 个用例，不需要联网）

```bash
cd Peek
.venv/bin/python -m unittest discover -s tests -v
# Windows: .venv\Scripts\python.exe -m unittest discover -s tests -v

# 流程门禁：检查 specs 与 ADR 是否符合 SDD/TDD 规范
.venv\Scripts\python.exe scripts\check_flow.py
```

开发协作者（包括 AI）动手前请先读仓库根目录 `AGENTS.md` 与 `docs/README.md`；新需求先复制 `specs/_template/` 建 spec，按 `docs/工程/工作流.md` 的 Red → Green → Refactor 推进，提交前必须同时通过 `check_flow.py` 与全量测试。Git 分支、提交信息、本地钩子与版本标签见 `docs/工程/Git规范.md`；首次克隆后执行 `git config --local core.hooksPath .githooks` 与 `git config --local commit.template .gitmessage`。详见 `docs/README.md`。

覆盖内容：

| 测试文件 | 用例数 | 覆盖点 |
|---|---|---|
| `tests/test_textutil.py` | 22 | URL 规范化（跟踪参数、非法端口、凭据、IPv6）、HTML 清洗、标题指纹、时间与语言识别、分类标签、热度公式、LIKE 转义 |
| `tests/test_db.py` | 16 | 初始化与设置、URL/标题去重、多源合并与 +5 加成、实测优先与主信源切换、时间窗/分类/排序/分页、搜索通配符（含中文译文）、收藏、快照导入与清理、坏种子容错、译文迁移/失效/快照校验/统计与补译队列 |
| `tests/test_digest.py` | 5 | 简报分组、编辑式配比、条目字段（中文标题/原题/中文概述）、时间窗、limit 夹取、空态 |
| `tests/test_ingest.py` | 19 | RSS/Atom 解析与窗口过滤、AI 过滤源、HTTP 错误、坏 Feed、超大 Feed、HN 规则与公式、GitHub 解析与限流、并发聚合与跳过 |
| `tests/test_service.py` | 15 | 刷新成功/部分失败/全失败、6 源阈值保留快照、冷却跳过、异常兜底、取消收尾、定时计划、scheduler 循环、刷新完成唤醒翻译回调 |
| `tests/test_translate.py` | 16 | 中英文判断、标题/摘要清洗与占位过滤、术语纠正、中英混排与截断、火山主通道重试、MyMemory 回退、异常响应结构、后台队列、中文/GitHub/无摘要跳过、失败记录与补译、连续失败中止与退避 |
| `tests/test_api.py` | 21 | 健康检查、静态资源、安全响应头、bootstrap（含 `translation` 译制统计）、查询参数校验、严格布尔/整数、收藏、设置与调大范围触发补抓、简报、导出（含译文）、补译接口 |
| `tests/test_scripts.py` | 3 | `build_seed.py --db` 不污染原库、`--limit`/元数据、内置快照有效性 |
| `tests/test_check_flow.py` | 8 | 知识库必备文件与模板、工作流文档关键内容、门禁正确路径/缺 plan/AC 未映射/active 缺测试或红记录/非法命名与状态/ADR 缺章节/当前仓库集成 |
| `tests/test_delivery.py` | 7 | 交付、备份恢复、浏览器夹具、设计预算和规格引用 |
| `tests/test_git_workflow.py` | 7 | 提交信息规范（合法提交、非法 type/摘要/超长标题、行为类必带 spec 引用、chore/docs 免引用）、钩子与属性/忽略配置、Git 规范文档与索引、门禁集成、仓库初始化与运行时文件不入库 |

### 2. 真实启动检查

```bash
# 终端 1：用一个干净的数据目录启动
python run.py --no-browser --port 8765 --data-dir /tmp/peek-check

# 终端 2：
curl http://127.0.0.1:8765/api/health
# {"status":"ok","app":"Peek","version":"1.0.0","time":"...","items":...}
```

首次打开会看到 `[Peek] 已从内置快照导入 204 条资讯；启动后会尝试在线同步。`；约 1 秒后自动开始一轮同步，完成后侧栏“信源健康”通常为 `16/16`（若个别站点在当前网络不可达，会显示“待恢复”并在下一轮自动重试），`/api/bootstrap` 中 `snapshot_items` 变为 0。

### 3. 浏览器手动走查清单

1. **今日速览**  热度模式从本页各类资讯选出热度最高的一条，其他资讯在下方列出。切换“最新”后直接按时间排序。
2. **收纳柜**  桌面从侧栏选择分类，窄屏从顶部选择分类。支持切换时间、排序和翻页。
3. **原文与详情**  点标题查看摘要、英文原题、标签、热度和来源。展开“计算方式”或“查看原文摘要”核对细节。
4. **收藏**：点卡片或详情里的星标，侧栏“收藏夹”计数 +1；刷新页面或重启服务后仍保留。
5. **搜索**：按 `/` 聚焦搜索框，输入中文关键词（如 `智能体`）或英文 `Claude`、`100%`：中文译标题与中文概述也参与搜索，只在当前时间窗内过滤；清空后恢复。
6. **设置**：右上角齿轮打开设置，把“抓取范围”从 7 天改为 14 天保存，会提示“正在按新的抓取范围补抓资讯”并自动开始同步；窗口关闭后设置持久化。设置弹窗“本机档案”里显示 `中文翻译 x/y`，服务不可用留下失败条目时可点“补译未完成条目”。
7. **简报**：点击“生成简报”“结果简报”或“收藏简报”，得到按四类分组的 Markdown，优先输出中文标题、`- 原题：`、`- 概述：` 与原文链接，并注明机器翻译；可复制或下载 `.md`。
8. **复制引用**：详情或收纳柜卡片点“复制引用”，得到 `《中文标题（原题：…）》 + 概述 + 来源 + 原文链接`。
9. **主题**：默认“跟随系统”；在系统深色模式下页面为深炭黑底、浅纸白字，手动切浅色/深色会记录到 `localStorage['peek.theme']`。
10. **导出**：设置底部“导出 JSON”下载 `peek-archive-YYYYMMDD-HHMM.json`，含 `items`（含 `title_zh`、`summary_zh`、`translation_status`、`translation_provider`）、`refs`、`heat_detail` 与设置。
11. **窄屏**：开发者工具切到 390×844，收纳柜不横向溢出，详情抽屉全屏展开。

### 4. Windows 本机部署验证记录（2026-12-23）

- 部署目录：`D:\Codebase\Peek`；`start.bat` 首次运行约 18 秒完成“发现 `D:\Path\anaconda3\python.exe`（Python 3.13.5）→ 创建项目内 `.venv` → 安装 19 个应用依赖 → 启动服务并返回健康检查”，未向系统 Python 写入任何包。
- 二次运行 `start.bat` 约 3.6 秒就绪：`.venv` 校验通过且依赖指纹一致，跳过 pip 安装，复用 `data\peek.db` 中已有的实时资讯（部署时为 197 条，随后同步更新为 205 条）。
- 隔离核对：`.venv\pyvenv.cfg` 为 `include-system-site-packages = false`；`.venv` 共 28.78 MB（19 个应用包 + pip）；基础 Anaconda `site-packages` 目录数保持 758、`fastapi` / `uvicorn` 仍未安装，用户 pip 缓存文件数与字节数不变。
- 旧版功能核对：本机单元测试全部通过（当时 **115 个**，翻译增量前 89 个、翻译实现后 113 个、补充两处评审修复后 115 个；当前基线 139 个，见第二节）；`/`、`/static/*`、`/api/items`、`/api/digest`、`/api/export`、收藏开关与严格布尔校验（非法值返回 422）均正常；用独立临时配置的无头 Chrome 在 1440×900 下截图，页面渲染正常（系统深色主题生效），侧栏显示 `LOCAL ONLY`。
- 真实同步：启动自动同步耗时 8.3 秒，15/16 信源成功，写入 197 条实时资讯（快照清零）；`huggingface.co` 在当前网络直连超时（curl 约 21 秒无法建立连接），界面按设计显示“15/16 · 1 个信源待恢复”，下一轮会自动重试。

### 5. 中文译制功能验证记录（2026-12-23）

- 数据迁移：`data/peek.db` 自动新增 `title_zh`、`summary_zh`、`translation_status`、`translation_error`、`translated_at`、`translation_provider` 列与 `idx_items_translation` 索引；原有归档、收藏、原文标题与摘要未改动。
- 全量回填：本机 205 条资讯全部译完：`done=205 / pending=0 / failed=0`；其中 `local=36`（中文内容、GitHub 仓库名或仅用来源模板生成中文概述）、`volcengine=169`。无新增依赖，`.venv\.peek-deps.sha` 与 19 个应用依赖保持不变。
- 样例核对：id 6 `I don't want your Claude output` → `我不想要你的 Claude 输出`；id 10 译作 `没有“防御访问”，Claude 不会在我自己的网站上完成 XSS 审计`；id 19 / 37 的 HN 仅 URL 摘要生成“Hacker News 社区正在热议…”概述；id 66 InfoQ 占位摘要 `点击查看原文>` 回退为“来自 InfoQ 中文 的报道…”；id 176 的 `Agent Engineering` 纠正为“智能体工程”。
- 接口核对：`GET /api/items?window=all&q=智能体` 命中 8 条（中文译标题/概述参与搜索）；`GET /api/digest?window=72h&category=all&limit=4` 输出中文标题、`- 原题：`、`- 概述：` 与原文链接；`GET /api/export` 205 条全部含 `title_zh` / `summary_zh`，示例 id 10 的 `translation_provider=volcengine`、`translation_status=done`。
- 浏览器实测（无头 Chrome 1440 宽，隔离 `%TEMP%` profile）：中文标题 + 英文原题副题、中文概述 + 可折叠原文摘要、中文关键词搜索（近 3 天找到 5 条）、设置中 `中文译制 205/205`、详情“复制引用”输出 `《中文标题（原题：…）》+ 概述 + 来源 + 原文链接` 均正常；console error / pageerror 为 **0**。截图：`docs/screenshots/13-translated-feed.png`、`14-translated-detail.png`、`15-translated-settings.png`、`16-translated-feed-dark.png`。
- 失败兜底与退避：模拟翻译服务整体不可用时，连续失败 4 次即中止本批，剩余条目保持 `pending`；后台按 5s 起、逐次翻倍、封顶 300s 退避重试，刷新完成或手动“补译”可提前唤醒；单条失败记录 `failed` 与原因，原文与抓取不受影响。

---

## 三、功能清单（逐项对应需求）

| 需求 | Peek 的做法 |
|---|---|
| 热点科技信息收集 | 16 个公开信源：模型/研究、AI 工具与产品、GitHub 新建高星开源项目、行业媒体与 HN 实测热议；可按 1/3/7/14/30 天回溯抓取 |
| 中文标题翻译 + 中文资讯概述 | 抓取/同步后自动入后台翻译队列，逐条生成中文标题 `title_zh` 与 1–3 句中文概述 `summary_zh` 并缓存本机；英文原题作为副题、原文摘要可折叠核对；中文译文同时用于搜索、简报、复制引用和 JSON 导出；中文内容与 GitHub 仓库名不重复翻译，只有 URL/占位摘要时使用不编造事实的来源模板 |
| 信息来源跳转、原链接佐证 | 每条都有 `url`（阅读原文）和 `refs`（来源列表）；多信源报道同一事件时按标题指纹合并，保留“N 源佐证”，详情里可逐个点开 |
| 资讯收纳柜，按种类/时间/热度分类 | 自动归入「模型 / 工具 / 开源 / 行业」四只抽屉；时间窗 24h/72h/168h/720h/全部；排序按热度 / 最新 / 归档时间 / 收藏；关键词搜索（同时匹配中文译标题与中文概述） |
| 数据只存本机 | FastAPI 仅监听 `127.0.0.1`；SQLite 在本地 `data/peek.db`（含译文缓存）；无账号、无遥测、无外部字体 CDN；可选 `GITHUB_TOKEN` 只存在你的环境变量里。自动翻译只把待译标题/摘要文本发往公开翻译接口，不发送账号、路径或归档数据，可用 `PEEK_DISABLE_TRANSLATION=1` 完全关闭 |
| 时间可自己调整 | 设置里可调“每次抓取回溯几天”“默认展示时间窗”“自动刷新间隔（0 关闭）”；调大抓取范围后自动补抓一轮 |
| 资料柜美观有趣 | 黑白灰 + 2px 硬边框 + 像素硬阴影；抽屉卡（DRAWER 00–04）、热搜格、档案编号、FILE CARD、档案柜像素插画、眼睛眨眼动效；支持 `prefers-reduced-motion` |
| 主动存放、减少操作压力 | 启动自动同步 + 定时静默同步（默认 60 分钟）；同步完成后自动排队翻译，译文完成前端静默刷新，无需逐条点击；所有资讯自动入柜、自动去重、自动分类打标；打开即可读 |
| 复古像素 + Apple 克制感 | 自托管 Fusion Pixel 12px 中文像素字体 + Press Start 2P 英文标签；暖纸底留白、清晰网格与克制的强调色（黑白灰）；深浅色跟随系统 |
| 电脑上办公、本地小工具 | Python 本地服务 + 浏览器界面；Windows/macOS/Linux 均可运行；不依赖 Docker、Node 或大模型 API Key |

### 其他顺手做好的细节

- **星标收藏夹**：收藏不随时间窗消失；支持只搜收藏。
- **本期简报**：按四个柜格分组、兼顾每类配额的 Markdown 简报（12 条精选），优先中文标题并附原题、中文概述、原文链接与热度依据，注明由机器翻译生成，适合直接粘进编辑后台。
- **复制引用**：一键复制 `《中文标题（原题：…）》`、概述、来源、发布时间与原文链接，方便写稿标注出处。
- **信源健康面板**：侧栏显示 `x/16` 在线数、16 格状态条与最近同步时间；失败信源不阻塞其他源，设置弹窗列出每个信源状态与错误原因；侧栏同时显示中文译制进度。
- **导出/备份**：设置里导出完整 JSON 档案（含 `refs`、`heat_detail`、`title_zh`、`summary_zh`、`translation_status`、`translation_provider`）。
- **离线兜底**：首次没联网或所有信源不可用，仍可浏览内置快照；成功源少于 6 个时不会误删快照。翻译接口不可用时原文照常浏览，失败条目可手动补译。
- **键盘可达**：`/` 聚焦搜索、`Esc` 关闭弹窗/抽屉、Tab 焦点圈定在弹窗内、关闭后恢复原焦点。

### 界面截图

| 浅色 | 深色（跟随系统） |
|---|---|
| ![浅色今日速览](docs/screenshots/01-feed-light.png) | ![深色今日速览](docs/screenshots/07-feed-dark.png) |
| ![浅色收纳柜](docs/screenshots/03-cabinet-light.png) | ![深色收纳柜](docs/screenshots/08-cabinet-dark.png) |
| ![浅色详情](docs/screenshots/04-detail-light.png) | ![深色详情](docs/screenshots/09-detail-dark.png) |
| ![设置](docs/screenshots/05-settings-light.png) | ![本期简报](docs/screenshots/06-digest-light.png) |

中文译制后的实拍截图（系统深色主题）：`docs/screenshots/13-translated-feed.png`（中文标题 + 英文原题副题）、`14-translated-detail.png`（中文概述 + 原题 + 原文摘要）、`15-translated-settings.png`（设置内译制统计与说明）、`16-translated-feed-dark.png`。

移动端 390×844 走查截图：`docs/screenshots/10-mobile-feed.png`、`11-mobile-cabinet.png`、`12-mobile-detail.png`。

---

## 四、四个柜格与热度怎么算

### 1. 自动归档规则

| 柜格 | 英文 | 收录什么 | 默认信源示例 |
|---|---|---|---|
| 模型 | MODELS | 通用大模型、研究突破、能力更新 | OpenAI News、HN 实测、综合媒体 AI 频道 |
| 工具 | TOOLS | AI 产品、编程工具、Agent/工作流、开发实践 | Hugging Face Blog、Latent Space、Simon Willison、GitHub Blog、InfoQ、爱范儿 |
| 开源 | OPEN SOURCE | 新建且涨星快的 GitHub 开源项目 | GitHub Search API（`topic:llm` / `topic:ai-agent` / `topic:generative-ai`） |
| 行业 | INDUSTRY | 商业、政策、算力、安全与行业方向 | MIT Tech Review、The Verge、WIRED、Ars Technica、IEEE Spectrum、Solidot、HN |

分类由关键词权重打分（标题+摘要命中按最多 3 次加权），命中不明确时回落到信源默认柜格；GitHub 条目固定归入「开源」。标签来自受控词表（OpenAI、Anthropic、Agent、MCP、RAG、开源、融资、芯片、监管、安全等）。所有规则都在本机可解释执行，不调用大模型。

### 2. 热度公式（前端详情与 README 一致）

| 来源 | 公式 | 范围 | 说明 |
|---|---|---|---|
| Hacker News 实测 | `18 + 12·log10(赞+1) + 9·log10(评+1)` | 20–100 | 例：634 赞、418 评 → **75.2**。权重刻意低于 GitHub 与 RSS 顶格估算，避免纯讨论帖霸榜 |
| GitHub 实测 | `26 + 10·log10(星+1) + 13·log10(日均涨星+1)` | 20–100 | 日均涨星 = 星数 ÷ 项目创建至今天数（最小 0.5 天）；新建且涨星快的项目更容易靠前 |
| RSS 时效估算 | `48 + 16×时效系数 + (信源权重−0.8)×15` | 30–78 | 时效系数 = `max(0, 1 − 已发布小时数 ÷ 抓取窗口小时数)`；不是互动实测，详情里会明确标注“时效估算” |

补充规则：

- **实测优先**：同一事件既有估算报道又有 HN / GitHub 实测时，保留较高的实测热度；HN 讨论先入库、随后原始媒体报道到达时，主信源切回媒体原文，HN 讨论仍作为佐证保留。
- **多源佐证加成**：同一事件被多个独立信源报道时，每个额外信源 +5 分，封顶 +12；佐证按“信源 + 规范化 URL”去重，不把同一篇文章的跟踪参数当作新信源。
- **高热阈值**：`≥75` 为高热（`high`），`55–74.9` 为中等，低于 `55` 为一般。
- 去重：先按规范化 URL（去 `utm_*`、`fbclid`、`gclid`、片段、`www.`、末尾斜杠，查询参数排序）；再对长度 ≥12 的标题做归一化指纹合并同事件。

### 3. 内置 16 个公开信源

| # | 信源 | 类型 | 默认柜格 | 抓取地址 | 回溯过滤 |
|---|---|---|---|---|---|
| 1 | OpenAI News | RSS | 模型 | `https://openai.com/news/rss.xml` | 否 |
| 2 | Hugging Face Blog | RSS | 工具 | `https://huggingface.co/blog/feed.xml` | 否 |
| 3 | MIT Technology Review · AI | RSS | 行业 | `https://www.technologyreview.com/topic/artificial-intelligence/feed` | 否 |
| 4 | The Verge · AI | RSS | 行业 | `https://www.theverge.com/rss/ai-artificial-intelligence/index.xml` | 否 |
| 5 | WIRED · AI | RSS | 行业 | `https://www.wired.com/feed/tag/ai/latest/rss` | 否 |
| 6 | Ars Technica · AI | RSS | 行业 | `https://arstechnica.com/ai/feed/` | 否 |
| 7 | IEEE Spectrum · AI | RSS | 行业 | `https://spectrum.ieee.org/feeds/topic/artificial-intelligence.rss` | 否 |
| 8 | ZDNET · AI | RSS | 工具 | `https://www.zdnet.com/topic/artificial-intelligence/rss.xml` | 否 |
| 9 | Latent Space | RSS | 工具 | `https://www.latent.space/feed` | 否 |
| 10 | Simon Willison's Weblog | RSS（Atom） | 工具 | `https://simonwillison.net/atom/everything/` | 仅 AI 相关 |
| 11 | GitHub Blog · AI & ML | RSS | 工具 | `https://github.blog/ai-and-ml/feed/` | 否 |
| 12 | InfoQ 中文 | RSS | 工具 | `https://www.infoq.cn/feed` | 仅 AI 相关 |
| 13 | 爱范儿 | RSS | 工具 | `https://www.ifanr.com/feed` | 仅 AI 相关 |
| 14 | Solidot · 科技 | RSS | 行业 | `https://www.solidot.org/index.rss` | 仅 AI 相关 |
| 15 | Hacker News · AI 热议 | Algolia 公共 API | 行业 | `https://hn.algolia.com/api/v1/search` | 仅保留有外链的讨论与 `Show HN`；跳过 `Ask HN` / `Tell HN` 与 0 赞帖 |
| 16 | GitHub · 开源新星 | GitHub Search API | 开源 | `https://api.github.com/search/repositories` | 只取抓取窗口内新建、8 星以上、按星数排序的项目；3 个 AI 主题并发 |

**没有纳入的信源**（调研阶段实测 401/404/410/429/503 或返回非 Feed HTML）：TechCrunch、VentureBeat、Google AI / DeepMind、Anthropic News、Import AI、One Useful Thing、36Kr、The Register、Microsoft AI、Meta AI、Mistral、Hugging Face Papers。抓取时若某个源暂时失败，会记录原因并在下次自动同步重试，不影响其他信源。

### 4. 合法性、礼貌抓取与隐私

- 只读取**公开发布**的 RSS/Atom、Hacker News Algolia 公共 API、GitHub 官方 Search API；不登录、不付费、不绕过验证码或反爬。
- 统一 `User-Agent: Peek/1.0.0 (personal local RSS reader; respectful public API usage)`；单信源超时 25 秒、并发上限 4、单个 Feed 超过 8 MB 跳过；GitHub 180 秒 / HN 20 秒冷却，避免触发公共 API 速率限制。
- 摘要只保留源站公开 Feed 中的文本并截断，**不改写原文、不伪造内容**；所有标题点开即到原文。
- **中文译制的外部请求边界**：后台翻译只对非中文标题/摘要发起请求，正文上限 280/460 字，只发送这两段文本；主通道为火山翻译公开网页接口（`https://translate.volcengine.com/crx/translate/v1/`），失败重试一次后回退 MyMemory 公共 API（`https://api.mymemory.translated.net/get`，可选环境变量 `PEEK_MYMEMORY_EMAIL` 作为联系邮箱）。不登录、不使用 API Key、不上传本机文件、收藏或历史；译文结果全部缓存到本机 SQLite，同一条不重复译。第三方服务可能记录请求日志，介意的话可设置 `PEEK_DISABLE_TRANSLATION=1` 完全关闭；界面与文档均明确标注“机器翻译”，并保留英文原题、原文摘要与原文链接供核对。
- 服务只监听 `127.0.0.1`，没有登录/注册/上传接口；数据只写本机 SQLite。可选环境变量 `GITHUB_TOKEN`（或 `PEEK_GITHUB_TOKEN`）只用于 GitHub API 鉴权，不会发送到其他位置。
- 内置 `seed.json` 是公开发布信息的离线快照，每条保留 `refs` 原文链接与热度依据；在线同步成功后替换为实时内容。

---

## 五、先调研再动手：选型对比与 License 记录

### 1. 同类整包项目（均未 fork / 未复制代码）

| 项目 | GitHub ★ 量级 | 维护状态（检索于 2026-12） | License | 体积 / 形态 | 与 Peek 的适配度 |
|---|---|---|---|---|---|
| [DIYgod/RSSHub](https://github.com/DIYgod/RSSHub) | 约 4.8 万★ | 活跃，持续发版 | **AGPL-3.0** | Node/TypeScript，npm 包 84 个依赖；偏服务端路由 | 低：需要另行开发本地收纳柜；AGPL 传染风险高；部署重 |
| [ourongxing/newsnow](https://github.com/ourongxing/newsnow) | 约 2.3 万★ | 仍活跃，但 README 说明当前版本不再接受贡献、下一代 NewsNext 已开等待名单 | MIT | TypeScript；多平台热榜、GitHub 登录同步、云端优先 | 低-中：偏全平台热榜与云端同步，无按事件合并与本地档案柜 |
| [Thysrael/Horizon](https://github.com/Thysrael/Horizon) | 约 1.5–1.6 万★ | 活跃 | MIT | Python；多源抓取 + LLM 打分/摘要 + 中英双语日报 + 推送 | 中：工作流值得借鉴，但偏 LLM 流水线与机器人推送，依赖 API Key，体量大于 Peek |
| [sansan0/TrendRadar](https://github.com/sansan0/TrendRadar) | 约 6.4 万★ | 活跃 | **GPL-3.0** | Python；全平台热榜/RSS + 关键词 + AI 分析 + 多渠道推送 | 低：偏监控推送；GPL 强 copyleft 不适合直接并入，且无本地收纳柜 |

**结论**：没有整包 fork。借鉴了 Horizon 的“多源抓取、去重合并、打分、按主题生成简报”的**思路与流程**，没有复制其代码；抓取、存储、热度公式、简报模板与前端均为独立实现。

### 2. 关键能力候选对比

| 能力 | 候选 | ★ 量级 | 维护状态 | License | 体积 / 依赖 | 适配度与选择 |
|---|---|---|---|---|---|---|
| Web API + 校验 | **FastAPI 0.168.4（选用）** | 约 10.5 万★ | 活跃（2026-12 发版） | MIT | 拉入 Starlette/Pydantic/OpenTelemetry 等，整环境 19 个应用依赖 | 高：异步、Pydantic 严格校验直接可用 |
| | Flask | 约 7.4 万★ | 活跃 | BSD-3-Clause | 轻，但同步 WSGI 为主 | 中：需自行拼请求校验与异步抓取整合 |
| | Starlette | 约 1.25 万★ | 活跃 | BSD-3-Clause | 最轻的 ASGI 层 | 中：请求体校验需手写或另配 Pydantic |
| ASGI 服务器 | **Uvicorn 0.58.0（选用）** | 约 1.1 万★ | 活跃 | BSD-3-Clause | 纯 Python + h11/click | 高：与 FastAPI 默认搭配，单进程本地服务足够 |
| HTTP 客户端 | **httpx 0.29.0（选用）** | 约 1.6 万★ | 活跃（2026-11 发版） | BSD-3-Clause | anyio/httpcore/h11/certifi/idna | 高：异步客户端与测试 MockTransport 同库 |
| | aiohttp | 约 1.66 万★ | 活跃 | Apache-2.0 AND MIT | 8 个传递依赖，偏客户端/服务端一体 | 中：异步抓取够用，但 Peek 不需要其服务端能力 |
| | requests | 成熟老牌 | 维护模式 | Apache-2.0 | 同步，不能直接 async | 低：需另起线程池或改用同步路由 |
| Feed 解析 | **feedparser 6.0.14（选用）** | 约 2.5k★ | 稳定（2026-07 发版） | BSD-2-Clause | 小，1 个辅助依赖 | 高：RSS/Atom 兼容性成熟，不手写 XML |
| | 标准库 `xml.etree` 自写解析 | — | 随 Python | PSF | 0 依赖 | 低：要自己处理命名空间、日期、异常编码与多种 Feed 方言 |
| 定时刷新 | **asyncio 循环 + SQLite runs（选用）** | 标准库 | — | PSF | 0 新增依赖，约 40 行 | 高：单机单任务 + 持久化运行记录，足够透明 |
| | APScheduler | 约 7.6k★ | 活跃 | MIT | 约 2 个运行时依赖 | 中：cron/多 job store 用不上，为单个循环增依赖不划算 |
| | 系统 cron / 任务计划 | — | — | — | 0 依赖 | 低：跨平台配置不一，无法支持界面手动触发/冷却/状态展示 |
| 存储 | **标准库 sqlite3（选用）** | 标准库 | — | PSF | 0 新增依赖，单文件约 440 KB | 高：4 张表、单用户，WAL + 手写 SQL 足够 |
| | SQLAlchemy | 约 1.2 万★ | 活跃 | MIT | 较重，异步需额外会话层 | 低：简单本地库收益有限 |
| | JSON 文件直存 | — | — | — | 无依赖 | 低：并发写、索引筛选、事务与分页都要自己造 |
| 前端 | **原生 ES Modules + 自托管资源（选用）** | — | — | MIT（项目自身） | 0 构建依赖；web 共约 0.8 MB（含 0.6 MB 中文字体） | 高：离线直接打开、无 Node；状态简单 |
| | React / Vue + Vite | 十万★级 | 活跃 | MIT | 需 Node 构建链、依赖数量与产物体积明显增加 | 低：小工具引入整套构建与运行时成本过高 |

### 3. 依赖数量、体积与许可证风险

- 直接依赖 4 个（`requirements.txt`）：`fastapi==0.168.4`、`uvicorn==0.58.0`、`httpx==0.29.0`、`feedparser==6.0.14`。
- 安装后共 **19 个应用 distribution + pip = 20 个**；Windows 本机项目内 `.venv` 约 **28.8 MB**（Linux 开发环境约 **34 MB**）；`web/` 约 **0.8 MB**；`data/seed.json` 约 **234 KB**。
- **没有 GPL / AGPL 运行时依赖**；唯一需要登记的是 `certifi` 的 **MPL-2.0**（文件级弱 copyleft，未修改、原样随环境安装）。其余为 MIT / BSD-3-Clause / BSD-2-Clause / PSF-2.0 / Apache-2.0。
- `fastapi 0.168.4`、`starlette 1.11.2`、`uvicorn 0.58.0` 要求 **Python ≥ 3.11**；`run.py` 与 `start.*` 已统一按 3.11+ 校验。
- 完整依赖清单、字体/图标许可证与出处见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)，字体/图标原始许可证文本随 `web/assets/fonts/` 附带。

### 4. 中文标题与中文概述能力选型对比（2026-12 检索）

| 候选方案 | ★ 量级 | 维护状态 | License | 体积 / 依赖 | 适配度与结论 |
|---|---|---|---|---|---|
| **公开翻译接口薄适配（选用）**：火山翻译 crx 主通道 + MyMemory 备通道，直接复用已有 `httpx` | 不适用（非代码库；公开网页/公共 API 服务） | 接口实测可用（2026-12-23 本机 205 条全部译完） | 不引入第三方代码；遵守公开接口常规访问，不批量刷取 | **0 新增依赖、0 新增安装体积**；仅新增 `peek/translate.py` 约 500 行薄客户端与队列 | **高**：无 API Key、开箱即用，科技专有名词译文质量优于本地小模型；风险是第三方接口可能限流或变动，已做重试、回退、指数退避、缓存与原文保留，可一键禁用 |
| [argosopentech/argos-translate](https://github.com/argosopentech/argos-translate) | 约 6.7k★ | 活跃（2026-11 仍有提交，2026-02 发布 1.11.0） | MIT / CC0 | 需新增 CTranslate2、Stanza、SentencePiece 等依赖；每个英→中语言包约 65–196 MB；首次使用还要下载模型，CPU 推理较慢 | 中：完全离线、隐私最佳；但体积和依赖显著增加，Windows 需额外二进制/模型下载，译文质量与术语稳定性弱于云端主通道，不符合“零额外环境负担”的本地小工具定位 |
| [LibreTranslate/LibreTranslate](https://github.com/LibreTranslate/LibreTranslate) | 约 1.4 万–1.8 万★（不同索引 2026-12 数据） | 活跃（持续发版） | **AGPL-3.0** | 需常驻本地翻译服务进程 + Argos 模型；资源占用与部署复杂度更高 | 低：AGPL 强 copyleft 对后续分发不友好，且要多维护一个本地服务进程；质量同样受 Argos 模型限制 |

**结论**：翻译能力采用“公开接口 + 适配层”的薄方案，不引入翻译框架或本地模型；自研部分仅限产品规则（中英文判断、GitHub 仓库名跳过、占位摘要回退、术语表纠正、概述句末截断、失败退避与数据库缓存），HTTP、异步、存储与重试复用现有 `httpx` / `asyncio` / `sqlite3`。因此 **`requirements.txt` 不变、依赖仍为 4 个直接依赖（安装后 19 个应用 distribution + pip）**，没有新增 GPL/AGPL 代码或许可证风险。数据外发边界见第四节第 4 小节。

---

## 六、两轮独立代码评审摘要

> 平台没有启用多厂商子 Agent / 多模型并行评审入口，因此按开发方式允许的替代方式执行了**两轮独立复检**：第一轮只看架构、依赖与“是否重复造轮子”，第二轮专查安全、正确性与边界。完整记录见 [`docs/评审记录.md`](docs/评审记录.md)。

两轮都明确回答了：

1. **是否已有成熟库可直接用？** 是。Web 框架、ASGI 服务器、HTTP 客户端、Feed 解析、请求校验、SQLite 驱动都采用成熟开源库；没有发现遗漏的可用整包或关键库。自研只保留产品特有规则（去重合并、热度公式、分类词表、简报排版、像素 UI）。
2. **是否在重复实现已有的轮子？** 否。没有手写 HTTP、RSS/XML 解析器、Web 框架、JSON 校验器或前端框架；定时循环、URL 规范化、HTML 清洗是薄胶水/领域规则，已用测试固定，若后续需求膨胀再替换为 `trafilatura` / `yarl` 等成熟库。

**根据评审结论实际修正的内容**（均补了测试或重新验证）：

| 轮次 | 问题 | 修正 |
|---|---|---|
| 第一轮 | 简报先取全库前 400 条再按分类过滤，可能截断小分类；且存在重复分支 | `peek/digest.py` 改为分类直接查询 + 编辑式配额 + 全局热度补足，去掉重复分支 |
| 第一轮 | `start.sh` 依赖 `shasum`；`start.bat` 标记不随依赖变化失效 | 两端统一 Python 计算 `requirements.txt` SHA-256 写入 `.venv/.peek-deps.sha`；`start.sh` 加可执行权限 |
| 第一轮 | 文档/脚本写 Python 3.10+，但 FastAPI/Uvicorn 实际要求 ≥3.11 | `run.py`、`start.sh`、`start.bat` 统一为 3.11+ |
| 第二轮 | 同一信源带不同 `utm_*` 的链接会被算成多源，虚增佐证与热度 | `_merge_refs` 按规范化 URL 去重；`_count_ref_sources` 按不同 `source_id` 计数 |
| 第二轮 | API 把 `"yes"` 宽松转为 `true`、把字符串数字转成整数 | `StarBody.starred` 用 `StrictBool`，`SettingsBody` 整数项用 `StrictInt` |
| 第二轮 | 刷新任务被取消时 `runs` 表残留 `running` | 单独捕获 `asyncio.CancelledError`，写 `error` + 取消说明并落 `finished_at` 后再抛出 |
| 第二轮 | 快照导入 `INSERT OR IGNORE` 忽略重复后仍计数 | 仅 `rowcount > 0` 时递增 |
| 第二轮 | 非法端口 URL 会抛异常并拖垮整个信源 | `canonicalize_url` 捕获 `ValueError` 返回 `None`，同时处理 IPv6 与凭据剥离 |
| 第二轮 | `build_seed.py --db` 指向空库会把旧 `seed.json` 导入原库 | 读取已有库时使用不存在的 seed 路径，不加载旧快照 |

未处理项也已如实记录：暂未加 CSP（首屏内联主题脚本与 blob 下载的兼容权衡）、不设登录（单用户 `127.0.0.1` 本地工具的设计前提）。Windows `start.bat` 已在 Windows 本机完成首次创建、二次复用与真实同步验证，并补充了 `.venv` / `PYTHONNOUSERSITE=1` / `--no-cache-dir` 等隔离措施，记录见 `docs/评审记录.md` 与本文第二节。

### 中文译制增量的补充两轮复检（2026-12-23）

按同样方式对新增的中文标题与中文概述能力做了两轮独立复检，完整记录见 [`docs/评审记录.md`](docs/评审记录.md) 文末《中文翻译功能补充评审》：

1. **是否已有成熟库可直接用？** 已有候选 Argos Translate（MIT，约 6.7k★，离线但需 65–196 MB 模型和 CTranslate2/Stanza 等重依赖）与 LibreTranslate（AGPL-3.0，需常驻服务）；权衡体积、Windows 隔离与许可证后，选用现有 `httpx` 直接适配公开翻译接口，**0 新增依赖**，不复制任何第三方代码。
2. **是否在重复实现已有的轮子？** 没有手写 HTTP 客户端、重试框架或翻译模型；翻译队列约 100 行，负责本产品特有的待译排序、中文/GitHub 跳过、占位摘要兜底、译文快照校验与失败退避。术语纠正表、句末截断与概述长度属于媒体编辑规则。

| 轮次 | 发现并修正的问题 |
|---|---|
| 第一轮（架构与选型） | digest 仍输出“摘要：”字段与旧测试不符，改为中文标题/原题/概述；本地摘要过短或为 `点击查看原文>` 占位符时仍被当作概述，调整为先判中文再判长度并过滤占位词；只有 URL/空摘要时新增不编造事实的来源模板 |
| 第二轮（正确性与边界） | 译文缓存可能贴到已更新内容上，`save_translation` 增加标题/摘要快照校验，合并更新变更时清空译文重回 `pending`；`_clip_source` 截断加省略号后超出 1 字，改为 `limit - 1`；`_mymemory` 对非对象 JSON、非数字 `responseStatus` 可能抛未捕获异常，统一转为 `TranslationError`；翻译服务持续失败时后台队列会立即重跑下一批，新增 5s→300s 指数退避并在刷新/补译时提前唤醒；测试遗留线程本地 SQLite 连接未关闭导致 Windows 临时库占用，`ApiTestCase.tearDown` 统一关闭 |

补充修复后测试从 113 增加到 **115 个，全部通过**（后续新增知识库与 Git 工作流测试，当前基线 139 个，见第二节）；本机 205 条实时资讯已全部译完并写入 `data/peek.db`，未新增依赖或许可证风险，详见 `docs/评审记录.md`。

---

## 七、架构、目录与 API

### 1. 目录结构

```text
Peek/
├── run.py                     # 本地启动入口（端口选择、数据目录、自动开浏览器）
├── start.sh / start.bat       # 一键脚本：检查 Python 3.11+、创建项目内 .venv、按依赖指纹安装并启动
├── requirements.txt           # 4 个直接依赖（精确版本）
├── LICENSE                    # 项目自身 MIT
├── THIRD_PARTY_NOTICES.md     # 第三方依赖 / 字体 / 图标许可证与出处
├── .venv/                     # 一键脚本生成的项目内隔离环境（不入版本库；删除可重置）
├── data/
│   ├── seed.json              # 内置离线快照（204 条，首次启动导入；不入版本库）
│   └── peek.db*               # 运行时本机数据库与 WAL/SHM 文件（自动生成，不入版本库）
├── docs/
│   ├── 评审记录.md            # 两轮独立评审全文
│   └── screenshots/           # 浅色 / 深色 / 移动端实拍截图
├── scripts/
│   └── build_seed.py          # 重建内置快照（--refresh 现场抓取 / --db 导出现有档案柜）
├── peek/
│   ├── app.py                 # FastAPI 路由、严格校验、安全响应头、静态托管
│   ├── catalog.py             # 4 个柜格、16 个信源、AI 关键词、分类与标签词表
│   ├── config.py              # 路径、默认设置、时间窗选项
│   ├── db.py                  # SQLite：去重合并、热度加成、筛选、收藏、快照、运行记录
│   ├── digest.py              # 中文 Markdown 简报生成
│   ├── ingest.py              # RSS/Atom、Hacker News Algolia、GitHub Search 抓取
│   ├── service.py             # 刷新编排、冷却、6 源阈值、asyncio 定时循环、取消收尾、刷新完成回调
│   ├── translate.py           # 中文标题/概述：公开翻译接口主备客户端、术语纠正、后台队列与失败退避
│   └── textutil.py            # URL 规范化、清洗、分类、打标、三条热度公式
├── web/
│   ├── index.html             # 单页静态壳（首屏内联主题脚本）
│   ├── css/style.css          # 黑白灰双主题、像素组件、响应式
│   ├── js/app.js              # 原生 ES Modules 状态与全部交互
│   ├── assets/fonts/          # Fusion Pixel 12px、Press Start 2P 与许可证
│   └── img/                   # icons.svg（Pixelarticons 符号表）、favicon.svg
├── tests/                     # 139 个 unittest 用例（不联网）
└── .gitignore
```

### 2. 一次刷新如何流转

```text
浏览器打开 /  (FastAPI 返回 index.html + 静态资源)
        │
        ▼
前端 GET /api/bootstrap  ──►  首次启动无库：SQLite 导入 data/seed.json（标记 is_snapshot=1）
        │                      scheduler_loop 0.8s 后判断最近成功同步是否超过 30 分钟
        ▼
RefreshManager._run()
  ├─ 读取 settings.fetch_window_days，应用 GitHub 180s / HN 20s 冷却 skip_ids
  ├─ fetch_all_sources()：httpx.AsyncClient 并发（上限 4）抓 16 个公开信源
  ├─ 每个信源记 source_status（ok / error / warn），单源异常隔离
  ├─ db.upsert_items()：规范化 URL 去重 → 标题指纹合并 → 实测优先 → 多源加成
  ├─ 成功源 ≥ 6 时 remove_unstarred_snapshots()
  └─ finish_run() 记录 runs 表（status、new/updated、errors、duration_ms）
        │
        ▼
前端每 1.2s 轮询 /api/bootstrap 直到 refreshing=false，随后刷新列表与信源健康卡
        │
        ▼
TranslationManager（刷新完成回调 / 启动 / 手动补译时唤醒）
  ├─ db.pending_translation_items()：按热度优先取待译条目（每批最多 600）
  ├─ 中文/GitHub owner/repo 标题跳过；中文摘要直接收短；仅 URL/占位摘要用来源模板兜底
  ├─ TranslationProvider：火山翻译（失败重试一次）→ MyMemory 回退，并发 2
  ├─ postprocess_translation()：中英混排空格、常见专有名词纠正、概述按句末截断
  ├─ db.save_translation()：标题/摘要快照一致才写入，标题或摘要变了则丢弃旧译文
  └─ 连续失败 4 次中止本批并按 5s→300s 退避；前端在有进展时每 2.5s 静默刷新译文
```

### 3. 数据库（4 张表）

- `items`：`fingerprint`（规范化 URL 的 SHA-1 前 24 位，唯一）、`canonical_url`（唯一）、标题/摘要/来源/作者/分类/标签/热度/基准热度/实测标记/热度依据 JSON/佐证 JSON/独立信源数/收藏/收藏时间/快照标记/语言/发布时间/抓取时间，以及中文译制列 `title_zh`（中文标题）、`summary_zh`（中文概述）、`translation_status`（`pending/done/failed`）、`translation_error`、`translated_at`、`translation_provider`（`local` / `volcengine` / `mymemory` / 组合）；索引 `idx_items_translation`。旧库启动时由 `Database._migrate()` 增量加列，不丢已有归档与收藏。
- `settings`：`fetch_window_days`（1/3/7/14/30，默认 7）、`default_window`（`24h/72h/168h/720h/all`，默认 `72h`）、`auto_refresh_minutes`（0/30/60/180，默认 60；0 = 关闭自动刷新）。
- `runs`：每次刷新一行（`trigger`、`status`、`new_count`、`updated_count`、`total_seen`、`errors` JSON、`duration_ms`）。
- `source_status`：16 个信源各自最近尝试/成功时间、错误、抓取条数与延迟；界面据此区分 `idle / ok / warn / error`。

### 4. HTTP API（均只在本机）

| 方法与路径 | 说明 |
|---|---|
| `GET /api/health` | 健康检查：`app/version/time/items` |
| `GET /api/bootstrap` | 应用信息、设置、统计（`stats.translation` 含 total/done/pending/failed）、16 个信源状态、`refreshing`、`translating`、`translation`（enabled/running/started_at/finished_at/last_error）、`next_refresh_at`、选项与数据目录 |
| `GET /api/items` | 查询参数：`window`（`24h/72h/168h/720h/all` 或 `1h–8760h`）、`category`（`all/model/tool/open_source/industry`）、`sort`（`heat/latest/added/starred`）、`q`（≤80 字，转义 LIKE 通配符，同时匹配原文标题/摘要、中文标题/概述、来源与标签）、`starred`、`limit`（1–400）、`offset`（0–2147483647）；返回 `items`（含 `title_zh`、`summary_zh`、`translation_status`、`translation_error`、`translated_at`、`translation_provider`）/`total`/`facets`/... |
| `PATCH /api/items/{id}/star` | 请求体 `{"starred": true|false}`（严格布尔）；返回更新后的条目，404 表示不存在 |
| `GET /api/digest` | 生成 Markdown 简报：`window`、`category`、`q`、`starred`、`limit`（1–40，默认 12）；标题优先中文译文并附 `- 原题：`，正文用 `- 概述：` 优先中文概述，附原文链接与机器翻译说明 |
| `GET /api/export` | 导出完整 JSON 档案（`Content-Disposition: peek-archive-YYYYMMDD-HHMM.json`），条目含中文译文与译制状态字段 |
| `POST /api/refresh` | 手动触发同步；若已在刷新返回 `started:false` 与原因 |
| `POST /api/translate/retry` | 把 `failed` 条目重置为 `pending` 并唤醒后台翻译队列；返回重置数量与最新 `translation` 状态 |
| `PUT /api/settings` | 可选字段 `fetch_window_days`、`default_window`、`auto_refresh_minutes`（严格整数）；调大抓取范围时自动触发 `settings` 刷新；返回设置、`refresh_started` 与最新 bootstrap |
| `/`、`/favicon.ico`、`/static/*` | 静态前端与资源；`/static` 挂载到 `web/` |

相关环境变量：`PEEK_DISABLE_TRANSLATION=1` 关闭后台中文翻译（启动时不创建翻译任务，已有译文仍显示）；`PEEK_MYMEMORY_EMAIL=you@example.com` 是 MyMemory 备用通道的可选联系邮箱；`PEEK_DISABLE_AUTO_REFRESH=1` 关闭自动刷新；`GITHUB_TOKEN` / `PEEK_GITHUB_TOKEN` 提高 GitHub API 额度。

响应头：`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`、`X-Frame-Options: DENY`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`；`/` 与 `/api/*` 带 `Cache-Control: no-store`。FastAPI 自带文档页已关闭。

### 5. 重建内置快照（可选）

```bash
# 现场抓取一轮公开信源（需要联网，约 7–8 秒）后重写 data/seed.json
.venv/bin/python scripts/build_seed.py --refresh

# 从已有档案柜导出（只导出实时条目，不把旧 seed 再导入原库）
.venv/bin/python scripts/build_seed.py --db data/peek.db --limit 200 --window-days 7
```

脚本支持 `--window-days 1|3|7|14|30`、`--limit N`、`--out PATH`；抓取状态不是 `ok/partial` 或没有条目时会中止并返回非零退出码。

---

## 八、逐条验收自查

| 验收标准 | 状态 | 证据 |
|---|---|---|
| 收集到的资讯有中文翻译标题 | ✅ | 205/205 条 `title_zh` 已写入本机数据库；卡片/收纳柜主标题为中文、详情附 `ORIGINAL` 原题；GitHub 仓库名与中文原题保持原名；`translation_status=done` |
| 收集到的资讯有中文概述 | ✅ | 205/205 条 `summary_zh` 已生成；英文摘要译为 1–3 句中文概述，中文摘要直接收短，仅 URL/占位摘要使用不编造事实的来源模板；详情可折叠查看原文摘要 |
| 中文译文用于检索、简报、导出与引用 | ✅ | 数据库搜索匹配 `title_zh`/`summary_zh`（实测 `智能体` 命中 8 条）；简报输出中文标题、原题、概述；导出 205 条均含译文；复制引用包含中文标题（原题）、概述、来源与原文链接 |
| 自动完成、不增加操作负担 | ✅ | 启动/同步完成自动入队并后台翻译，前端轮询到 `done` 变化后静默替换；设置只读展示进度，无需逐条操作；失败有退避与手动补译兜底 |
| 能合法收集有效的最新资讯 | ✅ | 16 个公开 RSS/官方 API；Linux 干净环境实测 16/16 成功、205 条实时资讯；Windows 本机实测 15/16 成功、197 条实时资讯（`huggingface.co` 在当前网络直连超时，自动重试）；只读公开内容，不登录不绕反爬；翻译仅调用公开接口并遵守常规访问频率，不批量刷取 |
| 时间可以根据用户自己调整 | ✅ | 设置里可调抓取回溯 1/3/7/14/30 天、默认时间窗 24h–全部、自动刷新 0/30/60/180 分钟；调大抓取范围自动补抓；收纳柜可切 24H/3天/7天/30天/全部与热度/最新排序 |
| 信息来源跳转、原链接佐证 | ✅ | 卡片与详情“原文/阅读原文”外链 `target=_blank rel="noopener noreferrer"`；多源事件展示 `N 源佐证` 与逐条链接；浏览器实测外链不触发详情抽屉；译文旁始终保留原题、原文摘要与原文链接 |
| 资讯收纳柜按种类/时间/热度分类 | ✅ | 4 个柜格（模型/工具/开源/行业）+ 全部抽屉；自动归类打标；5 档时间窗；热度/最新/归档时间/收藏排序；搜索；详情热度依据面板 |
| 资料柜美观有趣味 | ✅ | 黑白灰复古像素双主题、自托管像素字体、硬边框硬阴影、5 只抽屉卡、档案柜插画、眼睛眨眼动效；见 `docs/screenshots/`（含 13–16 中文译制实拍） |
| 主动存放、少繁琐操作 | ✅ | 打开自动同步 + 默认 60 分钟静默同步；自动去重分类；同步后自动翻译；内置快照兜底；所有操作在单页完成（无命令行手动整理） |
| 数据只存在本机 | ✅ | SQLite 位于 `data/peek.db`（含译文缓存）；服务只监听 `127.0.0.1`；无远程数据库/无遥测；导出文件由浏览器本地下载。翻译时只向公开翻译接口发送待译标题/摘要文本（不发送路径、账号、收藏或整库），可用 `PEEK_DISABLE_TRANSLATION=1` 关闭，详见隐私小节 |
| 黑白灰、复古像素、跟随系统、Apple 式克制 | ✅ | CSS 变量双主题；`html[data-theme=auto]` 使用 `prefers-color-scheme`（深色实测 body 背景 `rgb(13,13,12)`）；浅色暖纸底 `rgb(241,239,232)`；留白与层级清晰 |
| 本地小工具，自己在本地打开 | ✅ | Windows 双击 `start.bat`（本机实测首次 18 秒就绪、二次 3.6 秒就绪）、macOS/Linux `./start.sh` 或 `python run.py`；数据与虚拟环境都在项目目录内；自动打开 `127.0.0.1:8765` |
| 中文回复、代码中文注释、无 TODO/省略 | ✅ | 全部模块与测试注释为中文；关键逻辑无省略与 TODO；当前 **139 个** unittest 全部通过，`node --check web/js/app.js` 通过，`scripts/check_flow.py` 通过 |
| 先调研、候选对比、不重复造轮子、两轮评审 | ✅ | 本文第五节（含中文翻译选型）+ `docs/评审记录.md`（含中文翻译补充两轮复检）；两轮均回答两个必答问题并完成修正 |

### 自查时的已知限制（如实说明）

- **机器翻译质量有限**：中文标题与概述由机器翻译自动生成，偶有生硬直译或专有名词误译（例如个别摘要中的 “缪斯代理商” 等）；Peek 始终保留英文原题、原文摘要与原文链接，界面与简报均标注“机器翻译”，引用前请以原文为准。
- **外部翻译接口不是本地模型**：火山翻译 crx 与 MyMemory 均为第三方公开服务，可能限流、调整接口或改变可用性；不可用时译文会缺失但原文与抓取不受影响，后台自动退避重试，也可在设置中手动“补译未完成条目”；如要求翻译文本绝不出本机，可设 `PEEK_DISABLE_TRANSLATION=1` 关闭中文译制。
- 外部公开信源由第三方维护，个别站点可能临时限流、改版或受当前网络限制；Peek 会显示 `warn/error` 并在下一轮自动重试，不会阻塞其他来源。本机部署时 `huggingface.co` 无法直连，因此该源显示待恢复，其余 15 个信源正常。
- GitHub Search API 未认证时限额较低（约 10 次/分钟），Peek 每轮发 3 个查询；设置 `GITHUB_TOKEN` 可提高额度，界面设置弹窗会提示是否已配置。
- 内置快照和 RSS 摘要只保留源站公开 Feed 中的文本，可能比原文短；需要完整上下文时请点“阅读原文”。
- 由于平台没有可用的多厂商子 Agent 评审入口，两轮评审由主 Agent 独立复检完成；Windows `start.bat` 已在 Windows 本机完成首次创建、二次复用、真实同步与渲染验证（macOS/Linux 的 `start.sh` 已在 Linux 环境验证，未在 macOS 实机执行）。
- 项目为单用户本机工具，不提供登录/权限/远程访问；请勿把 `127.0.0.1` 端口反向代理到公网。

---

## 九、License 与致谢

- Peek 自身代码：**MIT**（见 `LICENSE`）。
- 前端像素字体与图标：Fusion Pixel（OFL-1.1，TakWolf）、Press Start 2P（OFL-1.1）、Pixelarticons（MIT，Gerrit Halfmann），许可证随文件附带。
- 感谢 FastAPI、Uvicorn、httpx、feedparser、Pydantic、Starlette 等开源项目；感谢 [Horizon](https://github.com/Thysrael/Horizon) 提供多源情报流的工作流思路。详细声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。

[本机备份与恢复](docs/工程/工作流.md#本机手动备份) · [交付门禁与设计预算](docs/工程/设计与性能.md)
