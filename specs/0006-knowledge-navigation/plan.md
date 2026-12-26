## 验收标准 → 测试映射
| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_docs.py::DocsTests::test_entry` | 首页与隐私 |
| AC-2 | `tests/test_docs.py::DocsTests::test_links` | 索引与路径 |
## 红绿记录
- 红：python -m unittest tests.test_docs 两项失败，原首页 485 行超过 90 行，索引缺少档案入口。
- 绿：scripts/verify.py 全量 141 项通过（16.124s），离线浏览器两档通过，流程门禁通过。
## 实施步骤
验证入口、拆分参考和档案、核对链接、运行门禁。
## 风险与回滚
旧节号失效时查归档索引，回退文档提交可恢复旧入口。
## 文档同步清单
README、docs、specs、AGENTS。

## 整理依据

旧首页同时有导航不清、事实重复和历史混排三种问题。读者为了找到命令需要越过多轮评审，因此优先按任务设置入口，其次合并重复事实并保留旧版本依据。

| 概念 | 维护时的具体要求 |
|---|---|
| [操作指南](https://diataxis.fr/) | 围绕一次任务给步骤，例如把备份与恢复链接指向同一份命令。 |
| [技术参考](https://diataxis.fr/) | 供精确查询的接口字段只在 API 契约维护。 |
| [教程](https://diataxis.fr/) | 让新用户依次完成浏览、核对、收藏和生成简报。 |
| [解释](https://diataxis.fr/) | 选型理由由 ADR 承接，避免挤占启动说明。 |
| [相对链接](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax) | 按文件位置引用专题，移动后检查目标是否存在。 |
| [章节链接](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax) | 从首页直达手动备份小节，标题变更时手动核对锚点。 |
| [标题层级](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax) | 用标题生成清晰大纲，每页一个主标题。 |
| [有序列表](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax) | 用编号表示有顺序的步骤，并列查询入口使用表格。 |

借鉴图书馆的主题索引，同一资料可以有多个入口，但现行事实只在一处更新。借鉴档案管理的版本追溯，旧记录保留原始语境，不能代替现行操作指南。

复用需求：用户首页只保留上手、核心任务、隐私与授权。开发文档按任务导航，历史结果归档。迁移后验证专题可达性，并手动复核章节链接。
