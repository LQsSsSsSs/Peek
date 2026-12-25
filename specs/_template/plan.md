# NNNN · 实现计划

## 验收标准 → 测试映射

| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_xxx.py::TestClass::test_case` | 说明这条测试如何证明 AC-1 |
| AC-2 | `tests/test_xxx.py::TestClass::test_other` | 说明这条测试如何证明 AC-2 |

> 测试引用格式固定为 `tests/test_xxx.py::TestClass::test_method`（顶层测试函数可写 `tests/test_xxx.py::test_func`）。
> `draft` 阶段允许测试文件尚未创建，但引用必须写成这个格式；`active` / `done` 阶段引用的测试文件与测试方法必须真实存在。
> 一个 AC 可以对应多个测试，用多行表格或多行引用列出。

## 红绿记录

- 红：先写测试并运行，贴出失败命令、失败断言或报错摘要（不允许“待填写”）。
- 绿：实现后运行全量测试，记录通过结果与耗时；状态改为 `done` 前必须填写。

## 实施步骤

1. 写 / 更新 spec 与 plan。
2. 先写失败测试（Red）。
3. 最小实现让测试通过（Green）。
4. 重构并保持全量测试全绿（Refactor）。
5. 同步受影响的 L2 文档，必要时新增 ADR。
6. 运行 `scripts/check_flow.py` 与全量测试，把 spec 状态改为 `done`。

## 风险与回滚

- 风险：
- 回滚方式：只回退本次改动的代码、测试与文档；不得破坏 `data/peek.db`。

## 文档同步清单

- [ ] `docs/架构/数据模型.md`（若改表/字段/去重规则）
- [ ] `docs/架构/API契约.md`（若增改端点/参数/返回）
- [ ] `docs/领域/术语表.md`（若新增领域词）
- [ ] `docs/架构/系统总览.md`（若改运行时/模块职责）
- [ ] `docs/决策/NNNN-*.md`（若产生新的技术取舍）
- [ ] `README.md`（若用户可见行为/启动方式/验证方式变化）