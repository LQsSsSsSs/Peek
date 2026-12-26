<p align="center"><img src="web/img/favicon.svg" width="64" alt="Peek 像素眼睛"></p>
<h1 align="center">Peek · AI 资讯收纳柜</h1>
<p align="center"><strong>把「我记得在哪儿看过」变成「找到了！」</strong></p>
<p align="center">16 个信源　·　4 只抽屉　·　1 份 Markdown 简报</p>

Peek 在你的电脑上定时收集 AI 资讯，合并重复报道，分好类，配上中文摘要。早上扫一眼新鲜事，下午翻出原文，周五把选题打包带走。

[快速启动](#快速启动) · [信源与热度](docs/产品/信源与热度.md) · [备份与恢复](docs/工程/工作流.md#本机手动备份) · [项目知识库](docs/README.md)

![Peek 午夜灰界面，左侧是四类抽屉，右侧是今日精选和更多动态](docs/screenshots/peek-preview.png)

<p align="center"><sub>今日速览 · 午夜灰主题 · 图中选题和信源为演示数据</sub></p>

## 今天拉开哪只抽屉？

| 你在找什么？ | 打开这里 |
| --- | --- |
| 我的笔记本能跑得动这个新模型吗？ | 🧠 **模型** · 新发布、能力评测 |
| 两小时的播客，谁能帮我记笔记？ | 🛠️ **工具** · 新应用、产品更新 |
| 这个周末，给闲置的旧电脑找点活？ | 📦 **开源** · GitHub 热门项目 |
| 大家怎么突然都在聊同一家公司？ | 🗞️ **行业** · 公司动态、产业新闻 |

## 快速启动

[下载 ZIP](https://github.com/LQsSsSsSs/Peek/archive/refs/heads/main.zip) 并解压，准备好 **Python 3.11+**。首次启动需要联网安装依赖，脚本会在项目内创建 `.venv`。

> **想关掉在线翻译？** 默认会把待译标题和摘要发送给火山翻译或 MyMemory。可在首次启动前[关闭翻译](#关闭翻译)。

| 系统 | 在项目目录操作 |
| --- | --- |
| Windows | 双击 `start.bat` |
| macOS / Linux | 运行 `./start.sh`。若提示没有执行权限，先运行 `chmod +x start.sh` |

浏览器默认打开 [127.0.0.1:8765](http://127.0.0.1:8765/)，实际端口以终端为准。首次使用可先看内置快照，断网后仍能翻阅本机归档。按 `Ctrl+C` 停止服务。

## 试一圈，给周报找个选题

1. **捞一条线索**　在「今日速览」切到「7 天」，按 <kbd>/</kbd> 搜索「模型」。按热度看精选，切到「最新」追进展。
2. **翻翻出处**　点标题看摘要、标签和热度依据。机器翻译可能出错，引用前记得核对原文。按 <kbd>Esc</kbd> 返回。
3. **留一颗星**　点 ☆ 放进收藏夹。下周就算只看最近 24 小时，收藏夹里依然能搜到它。
4. **交稿前打包**　点「生成简报」，从当前范围精选最多 12 条。复制 Markdown 或下载 `.md`，再写上自己的判断。

## 数据放在哪儿？

Peek 只监听本机，无需账号。归档和收藏保存在 `data/peek.db`。同步时会访问公开信源，设置里可以查看各源状态、导出 JSON。

换电脑前记得[手动备份](docs/工程/工作流.md#本机手动备份)。恢复会写入新目录，保留原库。GitHub 仓库不保存你的个人数据库。

### 关闭翻译

译文缓存在本机。要关闭在线翻译，请在项目目录用以下命令启动，设置仅对当前终端会话或本次命令生效。

```powershell
# Windows PowerShell
$env:PEEK_DISABLE_TRANSLATION = "1"
.\start.bat
```

```sh
# macOS / Linux
PEEK_DISABLE_TRANSLATION=1 ./start.sh
```

## 拆开收纳柜

Python · FastAPI · SQLite · 原生 JavaScript。前端无需构建。

[启动与验证](docs/工程/启动与验证.md) · [协作契约](AGENTS.md) · [规格索引](specs/README.md) · [开发工作流](docs/工程/工作流.md) · [历史档案](docs/档案/README.md)

## 授权与致谢

- Peek 自身代码：**MIT**（见 [LICENSE](LICENSE)）。
- 前端像素字体与图标：Fusion Pixel（OFL-1.1，TakWolf）、Press Start 2P（OFL-1.1）、Pixelarticons（MIT，Gerrit Halfmann），许可证随文件附带。
- 感谢 FastAPI、Uvicorn、httpx、feedparser、Pydantic、Starlette 等开源项目；感谢 [Horizon](https://github.com/Thysrael/Horizon) 提供多源情报流的工作流思路。详细声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
