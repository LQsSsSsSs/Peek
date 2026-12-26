# Peek · AI 资讯收纳柜

Peek 把 AI 资讯分进模型、工具、开源、行业四类。你可以浏览中文摘要、核对原文、收藏选题，再生成 Markdown 简报。所有归档保存在本机。

[知识库](docs/README.md) · [信源与热度](docs/产品/信源与热度.md) · [备份与恢复](docs/工程/工作流.md#本机手动备份) · [开发与验证](docs/工程/启动与验证.md)

## 启动

准备 Python 3.11 或更高版本。首次启动需要联网安装依赖，脚本会在项目内创建 `.venv`。

| 系统 | 操作 |
|---|---|
| Windows | 双击 `start.bat` |
| macOS / Linux | 在项目目录执行 `./start.sh`。若提示没有执行权限，先运行 `chmod +x start.sh` |

浏览器默认打开 `http://127.0.0.1:8765/`，实际端口以终端为准。按 `Ctrl+C` 退出。断网时仍可浏览归档，首次使用可查看内置快照。

## 从浏览到简报

1. **找资讯**　打开「今日速览」，按热度看精选，或切到「最新」。在「收纳柜」按分类和时间筛选，按 `/` 搜索。
2. **核对来源**　点标题查看完整摘要、标签和热度依据。机器翻译可能有误，引用前请打开原文。按 `Esc` 关闭详情。
3. **保留选题**　点星标收藏。收藏夹跨时间范围保留内容，也能单独搜索。
4. **生成简报**　从当前范围精选最多 12 条，复制 Markdown 或下载 `.md`。需要全部归档时，请在设置中导出 JSON。

## 数据与隐私

- 默认数据库为 `data/peek.db`。升级或迁移前请[手动备份](docs/工程/工作流.md#本机手动备份)。恢复只写入新目录，GitHub 不保存个人数据库。
- 应用只监听本机，无需账号。同步访问公开信源，各源状态可在设置查看。
- 自动翻译会将待译标题和摘要发送给火山翻译或 MyMemory，译文缓存在本机。若不希望发送，首次启动前设置环境变量 `PEEK_DISABLE_TRANSLATION=1`。

```powershell
# Windows，在项目目录运行
$env:PEEK_DISABLE_TRANSLATION = "1"
.\start.bat
```

macOS / Linux 可执行 `PEEK_DISABLE_TRANSLATION=1 ./start.sh`。以上设置仅对本次命令或终端会话生效。

## 参与开发

先读[协作契约](AGENTS.md)，再查[规格索引](specs/README.md)和[开发工作流](docs/工程/工作流.md)。历史截图、评审与验证结果见[档案](docs/档案/README.md)。

## 授权与致谢

- Peek 自身代码：**MIT**（见 [LICENSE](LICENSE)）。
- 前端像素字体与图标：Fusion Pixel（OFL-1.1，TakWolf）、Press Start 2P（OFL-1.1）、Pixelarticons（MIT，Gerrit Halfmann），许可证随文件附带。
- 感谢 FastAPI、Uvicorn、httpx、feedparser、Pydantic、Starlette 等开源项目；感谢 [Horizon](https://github.com/Thysrael/Horizon) 提供多源情报流的工作流思路。详细声明见 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
