"""知识库与 SDD/TDD 流程门禁测试：不联网，全部在临时目录或只读当前仓库。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts import check_flow

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_BASE_FILES = [
    "AGENTS.md",
    "README.md",
    "docs/README.md",
    "docs/产品/定位与边界.md",
    "docs/领域/术语表.md",
    "docs/架构/系统总览.md",
    "docs/架构/数据模型.md",
    "docs/架构/API契约.md",
    "docs/工程/工作流.md",
    "docs/工程/Git规范.md",
    "docs/决策/README.md",
    "specs/README.md",
    "specs/_template/spec.md",
    "specs/_template/plan.md",
]

VALID_SPEC = """---
id: 0001
title: 演示需求
status: done
created: 2026-12-25
updated: 2026-12-25
---

# 0001 · 演示需求

## 验收标准
- **AC-1**：演示行为可验证。
"""

VALID_PLAN = """# 0001 · 实现计划

## 验收标准 → 测试映射
| AC | 测试 | 说明 |
|---|---|---|
| AC-1 | `tests/test_demo.py::DemoTests::test_demo` | 演示用例 |

## 红绿记录
- 红：test_demo 首次运行失败，AssertionError。
- 绿：实现后 test_demo 通过。
"""

VALID_TEST = """import unittest


class DemoTests(unittest.TestCase):
    def test_demo(self):
        self.assertTrue(True)
"""


def make_repo(tmp: Path) -> Path:
    """构造最小合法仓库：必备文档、1 个合法 ADR、1 个 done spec 和对应测试。"""
    for rel in REQUIRED_BASE_FILES:
        target = tmp / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# 占位\n", encoding="utf-8")
    adr = tmp / "docs" / "决策" / "0001-test-adr.md"
    adr.write_text("# 0001 · 测试决策\n\n## 状态\n已接受\n\n## 决策\n仅用于测试。\n", encoding="utf-8")
    spec_dir = tmp / "specs" / "0001-demo"
    spec_dir.mkdir(parents=True)
    (spec_dir / "spec.md").write_text(VALID_SPEC, encoding="utf-8")
    (spec_dir / "plan.md").write_text(VALID_PLAN, encoding="utf-8")
    test_file = tmp / "tests" / "test_demo.py"
    test_file.parent.mkdir(parents=True, exist_ok=True)
    test_file.write_text(VALID_TEST, encoding="utf-8")
    return tmp


class KnowledgeBaseFilesTests(unittest.TestCase):
    def test_required_knowledge_base_files_and_templates_exist(self):
        required = [
            "specs/README.md",
            "specs/_template/spec.md",
            "specs/_template/plan.md",
            "specs/0001-knowledge-base-workflow/spec.md",
            "specs/0001-knowledge-base-workflow/plan.md",
            "docs/工程/工作流.md",
            "docs/决策/README.md",
            "docs/决策/0001-存储用标准库sqlite.md",
            "docs/决策/0002-前端不用框架和构建链.md",
            "docs/决策/0003-翻译走公开机器翻译接口.md",
            "docs/决策/0004-知识库与流程门禁同仓库.md",
            "scripts/check_flow.py",
        ]
        for rel in required:
            self.assertTrue((ROOT / rel).exists(), f"缺少知识库文件：{rel}")

        spec_tpl = (ROOT / "specs/_template/spec.md").read_text(encoding="utf-8")
        for needle in ("status: draft", "**AC-1**", "非目标", "待确认问题"):
            self.assertIn(needle, spec_tpl)
        plan_tpl = (ROOT / "specs/_template/plan.md").read_text(encoding="utf-8")
        for needle in ("tests/test_", "红：", "绿：", "验收标准 → 测试映射"):
            self.assertIn(needle, plan_tpl)

        docs_index = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        for needle in ("specs/README.md", "工程/工作流.md", "决策/README.md", "0004-知识库与流程门禁同仓库.md"):
            self.assertIn(needle, docs_index)

        adr_readme = (ROOT / "docs/决策/README.md").read_text(encoding="utf-8")
        for needle in ("ADRs", "状态", "模板", "0004-知识库与流程门禁同仓库.md"):
            self.assertIn(needle, adr_readme)

    def test_workflow_doc_contains_red_green_gate_and_commands(self):
        text = (ROOT / "docs/工程/工作流.md").read_text(encoding="utf-8")
        for needle in (
            "Red",
            "Green",
            "Refactor",
            "scripts/check_flow.py",
            "unittest discover",
            "Definition of Done",
            "ADR",
            "待确认问题",
        ):
            self.assertIn(needle, text)


class CheckFlowGateTests(unittest.TestCase):
    def test_valid_done_spec_passes_gate(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            result = check_flow.check_repo(repo)
            self.assertEqual(result.errors, [])
            self.assertEqual(result.specs, 1)
            self.assertEqual(result.adrs, 1)
            self.assertEqual(result.statuses.get("done"), 1)

    def test_missing_plan_or_ac_mapping_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            (repo / "specs/0001-demo/plan.md").unlink()
            errors = "\n".join(check_flow.check_repo(repo).errors)
            self.assertIn("缺少 plan.md", errors)
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(ROOT / "scripts/check_flow.py"), "--root", str(repo)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("流程门禁未通过", proc.stdout)

        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            plan = repo / "specs/0001-demo/plan.md"
            stripped = "\n".join(
                line for line in plan.read_text(encoding="utf-8").splitlines() if "| AC-1 |" not in line
            )
            plan.write_text(stripped, encoding="utf-8")
            errors = "\n".join(check_flow.check_repo(repo).errors)
            self.assertIn("AC-1", errors)
            self.assertIn("映射", errors)

    def test_active_spec_requires_existing_test_and_red_evidence(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            spec = repo / "specs/0001-demo/spec.md"
            spec.write_text(spec.read_text(encoding="utf-8").replace("status: done", "status: active"), encoding="utf-8")
            plan = repo / "specs/0001-demo/plan.md"
            changed = plan.read_text(encoding="utf-8").replace("test_demo`", "test_missing`")
            changed = "\n".join(line for line in changed.splitlines() if not line.startswith("- 红："))
            plan.write_text(changed + "\n", encoding="utf-8")
            errors = "\n".join(check_flow.check_repo(repo).errors)
            self.assertIn("test_missing", errors)
            self.assertIn("红：", errors)

    def test_bad_spec_name_or_status_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            spec = repo / "specs/0001-demo/spec.md"
            spec.write_text(spec.read_text(encoding="utf-8").replace("status: done", "status: doing"), encoding="utf-8")
            bad_dir = repo / "specs" / "bad-name"
            bad_dir.mkdir()
            (bad_dir / "spec.md").write_text(VALID_SPEC, encoding="utf-8")
            (bad_dir / "plan.md").write_text(VALID_PLAN, encoding="utf-8")
            errors = "\n".join(check_flow.check_repo(repo).errors)
            self.assertIn("doing", errors)
            self.assertIn("命名", errors)

    def test_adr_missing_required_sections_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            repo = make_repo(Path(td))
            (repo / "docs/决策/0002-bad.md").write_text(
                "# 0002 · 残缺决策\n\n## 状态\n已接受\n\n## 背景\n缺少决策章节。\n",
                encoding="utf-8",
            )
            errors = "\n".join(check_flow.check_repo(repo).errors)
            self.assertIn("0002-bad.md", errors)
            self.assertIn("决策", errors)

    def test_current_repo_passes_gate(self):
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(ROOT / "scripts/check_flow.py")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("流程门禁通过", proc.stdout)


if __name__ == "__main__":
    unittest.main()