## 验收标准 → 测试映射
| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_docs.py::DocsTests::test_entry` | 首页与隐私 |
| AC-2 | `tests/test_docs.py::DocsTests::test_links` | 索引与路径 |
## 红绿记录
- 红：python -m unittest tests.test_docs 两项失败，原首页 485 行超过 90 行，索引缺少档案入口。
- 绿：待填写
## 实施步骤
验证入口、拆分参考和档案、核对链接、运行门禁。
## 风险与回滚
旧节号失效时查归档索引，回退文档提交可恢复旧入口。
## 文档同步清单
README、docs、specs、AGENTS。
