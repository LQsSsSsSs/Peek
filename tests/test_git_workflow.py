"""Git 工作流测试：提交信息校验、钩子/属性配置、规范文档与仓库初始化。

不联网；仓库状态检查只读取本地 git 元数据，不写数据库。
"""

from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from scripts import check_flow
from scripts.check_commit_msg import validate_commit_message

ROOT = Path(__file__).resolve().parent.parent
SPEC_REF = "Refs: specs/0002-git-workflow-and-hooks"


class CommitMessageTests(unittest.TestCase):
    def test_accepts_feature_commit_with_spec_ref(self):
        message = f"feat(git): 添加提交信息校验\n\n{SPEC_REF}\n"
        self.assertEqual(validate_commit_message(message), [])

    def test_rejects_bad_header_type_or_length(self):
        bad_messages = [
            "更新了一些东西",
            "feature(git): 添加功能",
            "feat(git): 好",
            "feat(git): " + "很" * 80,
        ]
        for message in bad_messages:
            with self.subTest(message=message):
                self.assertTrue(validate_commit_message(message), "非法提交信息必须被拒绝")

    def test_behavior_commit_requires_spec_ref_while_chore_does_not(self):
        errors = validate_commit_message("fix(db): 修复去重合并逻辑\n")
        self.assertTrue(any("Refs: specs/" in error for error in errors))

        self.assertEqual(validate_commit_message("chore(repo): 初始化仓库与文档\n"), [])
        self.assertEqual(validate_commit_message("docs(git): 补充 Git 规范说明\n"), [])


class GitWorkflowFilesTests(unittest.TestCase):
    def test_hooks_attributes_and_gitignore_configured(self):
        pre_commit = (ROOT / ".githooks/pre-commit").read_text(encoding="utf-8")
        commit_msg = (ROOT / ".githooks/commit-msg").read_text(encoding="utf-8")
        attributes = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        gitignore = (ROOT / ".gitignore").read_text(encoding="utf-8")
        template = (ROOT / ".gitmessage").read_text(encoding="utf-8")

        self.assertIn("scripts/check_flow.py", pre_commit)
        self.assertIn("scripts/check_commit_msg.py", commit_msg)
        self.assertIn("* text=auto", attributes)
        self.assertIn("*.bat text eol=crlf", attributes)
        for pattern in (".venv/", "__pycache__/", "data/peek.db", "data/dev/"):
            self.assertIn(pattern, gitignore)
        self.assertIn("Refs: specs/", template)


class GitWorkflowDocsTests(unittest.TestCase):
    def test_git_workflow_doc_and_indexes_cover_rules(self):
        doc = (ROOT / "docs/工程/Git规范.md").read_text(encoding="utf-8")
        for needle in (
            "Conventional Commits",
            "Refs: specs/",
            "core.hooksPath",
            "pre-commit",
            "commit-msg",
            "Trunk-Based",
            "语义化版本",
            "回滚",
        ):
            self.assertIn(needle, doc)

        docs_index = (ROOT / "docs/README.md").read_text(encoding="utf-8")
        self.assertIn("工程/Git规范.md", docs_index)
        agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("docs/工程/Git规范.md", agents)
        self.assertIn("core.hooksPath", agents)

    def test_git_workflow_is_part_of_flow_gate(self):
        self.assertIn("docs/工程/Git规范.md", check_flow.REQUIRED_FILES)
        result = check_flow.check_repo(ROOT)
        self.assertEqual(result.errors, [])


class GitRepositoryTests(unittest.TestCase):
    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )

    def test_repo_initialized_with_main_hooks_and_ignored_runtime_data(self):
        inside = self._git("rev-parse", "--is-inside-work-tree")
        self.assertEqual(inside.returncode, 0, inside.stderr)
        self.assertEqual(inside.stdout.strip(), "true")

        branch = self._git("symbolic-ref", "--short", "HEAD")
        self.assertEqual(branch.returncode, 0, branch.stderr)
        self.assertEqual(branch.stdout.strip(), "main")

        hooks = self._git("config", "--local", "--get", "core.hooksPath")
        self.assertEqual(hooks.returncode, 0, hooks.stderr)
        self.assertEqual(hooks.stdout.strip(), ".githooks")

        for rel in (".venv/x", "data/peek.db", "data/peek.db-wal", "data/dev/peek.db", "__pycache__/x.pyc"):
            proc = self._git("check-ignore", "-q", rel)
            self.assertEqual(proc.returncode, 0, f"应被 .gitignore 忽略：{rel}")

        tracked = self._git("ls-files")
        self.assertEqual(tracked.returncode, 0, tracked.stderr)
        tracked_paths = set(tracked.stdout.splitlines())
        for forbidden in (".venv", "data/peek.db", "data/peek.db-wal", "data/peek.db-shm"):
            self.assertFalse(
                any(path == forbidden or path.startswith(forbidden + "/") for path in tracked_paths),
                f"运行时文件不应被 Git 跟踪：{forbidden}",
            )


if __name__ == "__main__":
    unittest.main()