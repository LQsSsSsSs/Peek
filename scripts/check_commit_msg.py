#!/usr/bin/env python3
"""Peek 提交信息校验器：Conventional Commits + 行为类提交的 spec 引用。

只使用 Python 标准库，不联网。用法：
    .venv\\Scripts\\python.exe scripts\\check_commit_msg.py <提交信息文件>
由 .githooks/commit-msg 自动调用；也可手动检查一个消息文件。
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ALLOWED_TYPES = (
    "feat",
    "fix",
    "docs",
    "refactor",
    "test",
    "chore",
    "perf",
    "build",
    "ci",
    "revert",
)
# 会改变代码行为的类型必须写明关联 spec，便于回溯到验收标准与测试。
BEHAVIOR_TYPES = {"feat", "fix", "refactor", "perf"}
HEADER_RE = re.compile(
    r"^(?P<type>[a-z]+)(?:\((?P<scope>[a-z0-9][a-z0-9_-]*)\))?(?P<breaking>!)?: (?P<summary>.+)$"
)
SPEC_REF_RE = re.compile(
    r"^Refs:\s*specs/(?P<spec>\d{4}-[a-z0-9]+(?:-[a-z0-9]+)*)/?\s*$",
    re.MULTILINE,
)
MAX_HEADER_LENGTH = 72
MIN_SUMMARY_LENGTH = 2


def validate_commit_message(message: str) -> list[str]:
    """返回错误列表；空列表表示提交信息合法。"""
    lines = [
        line.rstrip()
        for line in message.replace("\r\n", "\n").replace("\r", "\n").splitlines()
        if not line.lstrip().startswith("#")
    ]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ["提交信息为空：标题必须是 <type>(<scope>): <摘要>"]
    header = lines[0].strip()
    if not header:
        return ["提交信息标题为空：标题必须是 <type>(<scope>): <摘要>"]
    # 合并提交与 git revert 自动生成的消息不套用人工提交标题格式。
    if header.startswith("Merge ") or header.startswith('Revert "'):
        return []

    errors: list[str] = []
    match = HEADER_RE.fullmatch(header)
    if not match:
        errors.append(
            "提交标题不符合 Conventional Commits：应为 <type>(<scope>): <摘要>，"
            f"type 允许 {', '.join(ALLOWED_TYPES)}"
        )
        return errors

    commit_type = match.group("type")
    summary = match.group("summary").strip()
    breaking = bool(match.group("breaking"))
    if commit_type not in ALLOWED_TYPES:
        errors.append(f"提交类型 {commit_type!r} 不在允许列表：{', '.join(ALLOWED_TYPES)}")
    if len(summary) < MIN_SUMMARY_LENGTH:
        errors.append(f"提交摘要过短：至少 {MIN_SUMMARY_LENGTH} 个字符")
    if len(header) > MAX_HEADER_LENGTH:
        errors.append(f"提交标题过长：{len(header)} 字符，上限 {MAX_HEADER_LENGTH}")

    body = "\n".join(lines[1:])
    for ref in SPEC_REF_RE.finditer(body):
        slug = ref.group("spec")
        if not (Path(__file__).resolve().parents[1] / "specs" / slug / "spec.md").is_file():
            errors.append(f"引用的规格不存在：{slug}")
    needs_spec = commit_type in BEHAVIOR_TYPES or breaking
    if needs_spec and not SPEC_REF_RE.search(body):
        errors.append(
            "行为类提交必须在正文附加 spec 引用，例如：Refs: specs/0002-git-workflow-and-hooks"
        )
    return errors


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("用法：python scripts/check_commit_msg.py <提交信息文件>", file=sys.stderr)
        return 2
    path = Path(argv[0])
    if not path.is_file():
        print(f"找不到提交信息文件：{path}", file=sys.stderr)
        return 2
    message = path.read_text(encoding="utf-8", errors="replace")
    errors = validate_commit_message(message)
    if errors:
        print("提交信息未通过校验：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        print("规范见 docs/工程/Git规范.md", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))