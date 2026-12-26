# GitHub 首页实施计划

## 验收标准 → 测试映射

| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_docs.py::DocsTests::test_entry` | 预览与快速上手入口 |

## 红绿记录
- 红：test_entry 未在首页链接中找到 peek-preview.png。
- 绿：tests.test_docs 两项检查通过，已人工核对截图中的图标与文字。

## 实施步骤
扩充入口检查，用离线界面生成预览，改写首页并检查链接。

## 风险与回滚
标注示例数据。需要时回退本次文档提交。

## 文档同步清单
根 README 与规格索引。
