# API 契约

所有接口只在 `127.0.0.1` 上提供，无鉴权（本机单用户）。OpenAPI / Swagger / Redoc 已关闭（`docs_url=None`），本文件就是唯一的契约文档——**加了端点必须同步这里**。

## 一、端点总表

| 方法 | 路径 | 作用 | 后端实现 |
|---|---|---|---|
| GET | `/` | 返回 `web/index.html` | `index()` |
| GET | `/favicon.ico` | 返回 SVG favicon | `favicon()` |
| GET | `/static/*` | 静态资源（`web/` 整目录挂载） | `StaticFiles` |
| GET | `/api/health` | 健康检查 | `health()` |
| GET | `/api/bootstrap` | 首屏聚合：条目 + 分类计数 + 设置 + 信源+ 译制统计 + 刷新状态 | `_build_bootstrap` |
| GET | `/api/items` | 列表/筛选/搜索/分页 | `list_items()` |
| PATCH | `/api/items/{item_id}/star` | 收藏开关 | `star_item()` |
| POST | `/api/refresh` | 手动触发一次刷新（单飞） | `refresh()` |
| POST | `/api/translate/retry` | 失败译文全部放回待译并唤醒 | `retry_translation()` |
| PUT | `/api/settings` | 改设置（枚举校验） | `update_settings()` |
| GET | `/api/digest` | 生成 Markdown 简报 | `digest()` |
| GET | `/api/export` | 下载全量归档 JSON | `export_all()` |

## 二、关键契约

### `GET /api/items`

| 参数 | 类型 | 默认 | 约束 | 说明 |
|---|---|---|---|---|
| `window` | string | 取设置 | 见下方时间窗规则 | 展示时间窗 |
| `category` | string | `all` | `all` / `model` / `tool` / `open_source` / `industry` | 非法值 → 400「未知分类」 |
| `sort` | string | `heat` | `heat` / `latest` / `added` / `starred` | 非法值 → 400「未知排序方式」 |
| `q` | string | `""` | ≤ 80 字符 | 匹配中文标题/中文概述/原文标题/摘要，`%` 与 `_` 已转义 |
| `starred` | bool | `false` | 严格布尔 | 只看收藏 |
| `limit` | int | 160 | 1–400 | 越界 → 422 |
| `offset` | int | 0 | 0–2147483647 | 越界 → 422 |

返回：`{items, total, facets, window, window_hours, generated_at}`。`starred=true` 时默认时间窗为 `all`。

**时间窗规则**（`_resolve_window`）：
1. 显式 `window` 优先；否则 `starred=true` 用 `all`；否则用设置里的 `default_window`。
2. 合法值：`24h` / `72h` / `168h` / `720h` / `all`，或任意 `\d{1,4}h` 且 1 ≤ 小时 ≤ 8760。
3. 其他值 → 400「不支持的时间范围：xxx」。

### `PATCH /api/items/{item_id}/star`

Body：`{"starred": true}`。`starred` 是 `StrictBool`——只接受 JSON `true`/`false`，传 `"true"` / `1` / `"yes"` 一律 422（这是刻意的：宽松转换会让前端的 bug 静默通过）。条目不存在 → 404「条目不存在」。

返回：`{item}`（更新后的完整条目）。

### `POST /api/refresh`

无 Body。返回 `{started, reason, refreshing, started_at}`。

- 正在刷新时 `started=false`、`reason="正在同步中，请稍候"`，**不排队、不重复请求**。
- 前端应据此提示，而不是反复重试。

### `PUT /api/settings`

Body 三个字段都可选，但都必须**严格类型**（`StrictInt` / `str`）：

| 字段 | 允许值 | 非法时 |
|---|---|---|
| `fetch_window_days` | 1 / 3 / 7 / 14 / 30 | 400「抓取范围只支持 1 / 3 / 7 / 14 / 30 天」 |
| `default_window` | `24h` / `72h` / `168h` / `720h` / `all` | 400「默认时间窗不受支持」 |
| `auto_refresh_minutes` | 0 / 30 / 60 / 180 | 400「自动刷新间隔不受支持」 |

副作用：若 `fetch_window_days` 被调**大**，自动触发一次刷新，返回里 `refresh_started=true`。返回还内嵌完整的 `bootstrap`，前端不必二次请求。

### `GET /api/digest`

参数：`window`、`category`、`q`（≤80）、`starred`、`limit`（1–40，默认 12）。返回 Markdown 文本与分组结构；`limit` 越界 422，分类非法 400。

### `GET /api/export`

返回附件 `peek-archive-YYYYMMDD-HHMM.json`（**本地时区**时间戳）。内容：`app / version / exported_at / notice / settings / count / items[]`。`items` 含 `title_zh`、`summary_zh`、`translation_status`、`translation_provider`、`refs`、`heat_detail`。用于"把我的档案带走"，必须保持向后兼容：**只加字段，不改字段名，不删字段**。

### `GET /api/bootstrap`

聚合一次请求拿全首屏所需：`items`（默认窗口+热度排序）、`facets`（分类计数）、`settings`（含 `github_token_configured`）、`sources`（16 个信源状态）、`runs`（最近一次运行）、`translation`（pending/done/failed 统计）、`snapshot_items`（剩余快照数）、`manager`（是否在刷新、上次结果）。

**约定**：前端新增首屏依赖的数据，优先加进 bootstrap，而不是新开一个端点——首屏只发一次请求是当前的性能设计。

## 三、错误约定

| 状态码 | 场景 | 响应体 |
|---|---|---|
| 400 | 业务参数非法（未知分类/排序/时间窗/设置值） | `{"detail": "中文原因"}` |
| 404 | 条目不存在 | `{"detail": "条目不存在"}` |
| 422 | 类型或范围错误（FastAPI/Pydantic 自动） | FastAPI 标准校验结构 |
| 500 | 前端文件缺失等内部错误 | `{"detail": "..."}` |

规则：**能 400 就别 500**；`detail` 一律中文可读，前端可以直接展示。

## 四、响应头

所有响应默认带：`X-Content-Type-Options: nosniff`、`Referrer-Policy: no-referrer`、`X-Frame-Options: DENY`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`；`/` 与 `/api/*` 额外 `Cache-Control: no-store`。

## 五、加端点时的自检

- [ ] 参数用 `Query(...)` 声明 `ge/le/max_length`，不要手写解析
- [ ] 布尔/整数用 `StrictBool` / `StrictInt`
- [ ] 本文件已加行
- [ ] `tests/test_api.py` 覆盖：正常路径、参数越界、资源不存在
- [ ] 若改了返回结构，检查 `web/js/app.js` 的读取处是否都要改
