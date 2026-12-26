## 验收标准 → 测试映射
| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_delivery.py::DeliveryTests::test_unknown_ref` | 拒绝不存在的规格引用 |
| AC-2 | `tests/test_delivery.py::DeliveryTests::test_gate` | 统一执行规格、全量测试和离线前端检查 |
| AC-3 | `tests/test_delivery.py::DeliveryTests::test_index` | 索引覆盖所有规格及文档核查清单 |

## 红绿记录
- 红：python -m unittest tests.test_delivery tests.test_git_workflow tests.test_check_flow 返回 5 failures, 5 errors。分支被误判、中文解码失败、无效引用及索引断言失败，verify、snapshot、check_ui 模块和设计文档不存在。
- 绿：python scripts/verify.py 全量 139 项通过（24.929s），浏览器两组搜索 P95 均为 0.60 ms，流程门禁通过。
## 实施步骤
先跑目标测试，再实现命令、同步文档、运行全量门禁。
## 风险与回滚
环境差异可能影响门禁。回退对应提交，不删除备份。
## 文档同步清单
工程规范、规格索引、知识库索引。
