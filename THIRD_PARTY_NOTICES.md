# Peek 第三方组件与资源声明

Peek 自身代码以根目录 `LICENSE`（MIT）发布。本文汇总随项目分发的第三方依赖、字体与图标，以及仅借鉴思路、未复制代码的开源项目。版本与许可证核验时间为 2026-12-23（以当前虚拟环境中的安装包元数据为准）。

## 1. 运行时 Python 依赖

直接依赖只有 4 个（`requirements.txt`，均锁定版本）；安装后虚拟环境共有 **19 个应用依赖 distribution + pip（仅安装工具）= 20 个**，`site-packages` 约 28.2 MB，无 GPL / AGPL 组件。

| 包 | 版本 | 许可证 | 作用 |
|---|---|---|---|
| fastapi | 0.168.4 | MIT | 本地 JSON API 与参数校验（直接依赖） |
| uvicorn | 0.58.0 | BSD-3-Clause | 只监听 127.0.0.1 的 ASGI 服务器（直接依赖） |
| httpx | 0.29.0 | BSD-3-Clause | 并发抓取公开信源的异步 HTTP 客户端（直接依赖） |
| feedparser | 6.0.14 | BSD-2-Clause | RSS / Atom 解析（直接依赖） |
| feedparser-sgmllib | 2.2.0 | PSF-2.0 | feedparser 的兼容解析辅助 |
| starlette | 1.11.2 | BSD-3-Clause | FastAPI 底层 ASGI 框架 |
| pydantic | 2.14.4 | MIT | 请求体数据模型 |
| pydantic_core | 2.50.5 | MIT | pydantic 核心 |
| annotated-doc | 0.0.7 | MIT | FastAPI 依赖 |
| annotated-types | 0.8.0 | MIT | pydantic 依赖 |
| typing-inspection | 0.4.5 | MIT | pydantic 依赖 |
| typing_extensions | 4.16.0 | PSF-2.0 | 类型注解兼容层 |
| anyio | 4.16.0 | MIT | 异步/线程兼容层 |
| h11 | 0.16.0 | MIT | 纯 Python HTTP/1.1 协议实现 |
| httpcore | 1.0.9 | BSD-3-Clause | httpx 底层传输层 |
| idna | 3.22 | BSD-3-Clause | 国际化域名处理 |
| certifi | 2026.11.20 | MPL-2.0 | CA 根证书包 |
| click | 8.5.1 | BSD-3-Clause | uvicorn 命令行依赖 |
| opentelemetry-api | 1.46.2 | Apache-2.0 | FastAPI 0.168 的依赖 |
| pip | 25.0.1 | MIT | 虚拟环境安装工具，不属于应用运行逻辑 |

说明：

- 上述均为宽松/弱 copyleft 许可证。唯一需要留意的是 `certifi` 的 **MPL-2.0**（文件级弱 copyleft）：Peek 仅原样调用/随虚拟环境安装，未修改其源文件；若单独再分发 `certifi` 文件，应保留其许可证与版权声明。
- 完整许可证文本随各安装在 `.venv/lib/python3.12/site-packages/*.dist-info/licenses/`（或 `*.dist-info/LICENSE*`）中，不在源码目录重复拷贝；分发压缩包不包含 `.venv`，首次启动由 `pip` 按 `requirements.txt` 重新安装。
- 未引入任何 GPL / AGPL 运行时依赖；调研过但**没有引入**的 AGPL-3.0（RSSHub）与 GPL-3.0（TrendRadar）仅出现在选型文档中，不包含其代码或二进制。

## 2. 前端自托管资源

| 资源 | 作者 / 来源 | 许可证 | 位置 |
|---|---|---|---|
| Fusion Pixel 12px（`fusion-pixel-12.woff2`） | TakWolf · https://github.com/TakWolf/fusion-pixel-font | SIL Open Font License 1.1（Reserved Font Name “Fusion Pixel”） | `web/assets/fonts/`，附 `Fusion-Pixel-LICENSE.txt` |
| Press Start 2P（`press-start-2p-latin.woff2`） | The Press Start 2P Project Authors | SIL Open Font License 1.1（Reserved Font Name “Press Start 2P”） | `web/assets/fonts/`，附 `Press-Start-2P-LICENSE.txt` |
| Pixelarticons 图标（`web/img/icons.svg` 中的像素图标路径） | Gerrit Halfmann · https://github.com/halfmage/pixelarticons | MIT | `web/img/icons.svg`，附 `web/assets/fonts/Pixelarticons-LICENSE.txt` |

- 两个字体文件按 OFL-1.1 随项目附带原始许可证文本与原字体名，未用保留字体名发布修改版。
- `favicon.svg` 与界面中的档案柜、抽屉、印章等装饰性 SVG 由 Peek 项目自绘/组合；`icons.svg` 为 Pixelarticons 图标路径的符号表封装。
- 页面不加载任何第三方 CDN、统计脚本、远程字体或广告资源。

## 3. 仅借鉴思路、未复制代码的项目

| 项目 | License | 借鉴内容 | 是否有代码进入 Peek |
|---|---|---|---|
| [Thysrael/Horizon](https://github.com/Thysrael/Horizon) | MIT | “多源抓取 → 去重合并 → 打分排序 → 按主题生成简报”的工作流组织方式 | 否。Peek 的抓取、数据库、评分公式、简报模板均为独立实现 |
| [DIYgod/RSSHub](https://github.com/DIYgod/RSSHub) | AGPL-3.0 | 仅作为“通用 RSS 路由”候选调研，未部署、未 fork | 否 |
| [ourongxing/newsnow](https://github.com/ourongxing/newsnow) | MIT | 仅作为“热榜聚合面板”候选调研 | 否 |
| [sansan0/TrendRadar](https://github.com/sansan0/TrendRadar) | GPL-3.0 | 仅作为“热点监控 + 推送”候选调研 | 否 |

## 4. 许可风险提示

- Peek 不包含 GPL / AGPL 代码；如未来需要复制或修改 RSSHub / TrendRadar 的代码，须评估其强 copyleft 传染性（衍生作品需以同等许可证开源），当前已明确避免。
- `pip` 安装的传递依赖版本已由 `requirements.txt` 的直接依赖上限定住，但后续重新安装时若上游发布不兼容大版本，可重新运行 `scripts/build_seed.py` 与测试套件核验。
