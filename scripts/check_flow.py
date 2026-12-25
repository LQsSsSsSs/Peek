#!/usr/bin/env python3
"""Peek 流程门禁：检查知识库必备文件、spec 状态/AC→测试映射与 ADR 格式。

只使用 Python 标准库，不联网、不修改仓库文件。用法：
    .venv\\Scripts\\python.exe scripts\\check_flow.py
    .venv\\Scripts\\python.exe scripts\\check_flow.py --root <仓库目录>
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

VALID_STATUSES = ("draft", "active", "done", "superseded")
SPEC_DIR_RE = re.compile(r"^(\d{4})-[a-z0-9]+(?:-[a-z0-9]+)*$")
ADR_FILE_RE = re.compile(r"^(\d{4})-.+\.md$")
TEST_REF_RE = re.compile(r"^tests/[A-Za-z0-9_./-]+\.py(?:::[A-Za-z0-9_]+){1,2}$")
PLACEHOLDERS = ("待填写", "TODO", "TBD", "...")

REQUIRED_FILES = (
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
)


@dataclass
class GateResult:
    """门禁检查结果：errors 为空即通过。"""

    errors: list[str] = field(default_factory=list)
    specs: int = 0
    adrs: int = 0
    statuses: dict[str, int] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


def parse_front_matter(text: str) -> tuple[dict[str, str], str, str | None]:
    """解析文件开头的简单 key: value front matter，返回 (字段, 正文, 错误)。"""
    lines = text.lstrip("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text, "缺少 front matter（文件第一行应为 ---）"
    end = None
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            end = index
            break
    if end is None:
        return {}, text, "front matter 未闭合（缺少结束的 ---）"
    data: dict[str, str] = {}
    for line in lines[1:end]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            return {}, text, f"front matter 行格式错误：{line.strip()}"
        key, value = line.split(":", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    body = "\n".join(lines[end + 1 :])
    return data, body, None


def _is_iso_date(value: str) -> bool:
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _has_placeholder(value: str) -> bool:
    return any(token in value for token in PLACEHOLDERS)


def _has_evidence(plan_text: str, label: str) -> bool:
    """检查 plan.md 是否包含非占位的“红：”或“绿：”记录。"""
    pattern = re.compile(rf"^\s*[-*]\s*{label}\s*[：:]\s*(.+)$", re.M)
    for match in pattern.finditer(plan_text):
        value = match.group(1).strip()
        if value and not _has_placeholder(value):
            return True
    return False


def _load_test_symbols(
    root: Path, rel_path: str, cache: dict[str, tuple[set[str], dict[str, set[str]], str | None]]
) -> tuple[set[str], dict[str, set[str]], str | None]:
    """用 AST 收集测试文件里的顶层 test_ 函数与类内 test_ 方法。"""
    if rel_path in cache:
        return cache[rel_path]
    path = root / rel_path
    if not path.is_file():
        cache[rel_path] = (set(), {}, f"测试文件不存在：{rel_path}")
        return cache[rel_path]
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError) as exc:
        cache[rel_path] = (set(), {}, f"无法解析测试文件 {rel_path}：{exc}")
        return cache[rel_path]
    top_functions: set[str] = set()
    classes: dict[str, set[str]] = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"):
            top_functions.add(node.name)
        elif isinstance(node, ast.ClassDef):
            methods = {
                child.name
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)) and child.name.startswith("test_")
            }
            if methods:
                classes[node.name] = methods
    cache[rel_path] = (top_functions, classes, None)
    return cache[rel_path]


def _check_test_ref(
    root: Path, ref: str, cache: dict[str, tuple[set[str], dict[str, set[str]], str | None]]
) -> str | None:
    """校验测试引用（tests/test_x.py::TestClass::test_method）是否真实存在。"""
    if not TEST_REF_RE.fullmatch(ref):
        return f"测试引用格式不合法（应为 tests/test_xxx.py::TestClass::test_method）：{ref}"
    parts = ref.split("::")
    rel_path = parts[0]
    top_functions, classes, load_error = _load_test_symbols(root, rel_path, cache)
    if load_error:
        return load_error
    if len(parts) == 2:
        if parts[1] not in top_functions:
            return f"测试方法不存在：{ref}"
        return None
    class_name, method_name = parts[1], parts[2]
    if class_name not in classes or method_name not in classes[class_name]:
        return f"测试方法不存在：{ref}"
    return None


def _validate_spec_dir(
    root: Path,
    spec_dir: Path,
    result: GateResult,
    test_cache: dict[str, tuple[set[str], dict[str, set[str]], str | None]],
    seen_numbers: dict[str, str],
) -> None:
    """校验单个 spec 目录：命名、front matter、AC 编号、plan 映射与红绿证据。"""
    name = spec_dir.name
    result.specs += 1
    prefix = f"specs/{name}"

    match = SPEC_DIR_RE.match(name)
    if not match:
        result.errors.append(f"spec 目录命名不符合规范（应为 NNNN-英文小写 slug）：{prefix}")
    else:
        number = match.group(1)
        if number in seen_numbers:
            result.errors.append(f"spec 编号重复：{number}（{seen_numbers[number]} 与 {prefix}）")
        else:
            seen_numbers[number] = prefix

    spec_path = spec_dir / "spec.md"
    plan_path = spec_dir / "plan.md"

    plan_text = ""
    if not plan_path.is_file():
        result.errors.append(f"{prefix} 缺少 plan.md（需要把每条 AC 映射到测试并记录红绿证据）")
    else:
        plan_text = plan_path.read_text(encoding="utf-8")

    if not spec_path.is_file():
        result.errors.append(f"{prefix} 缺少 spec.md")
        return

    front_matter, body, fm_error = parse_front_matter(spec_path.read_text(encoding="utf-8"))
    if fm_error:
        result.errors.append(f"{prefix}/spec.md {fm_error}")
        return

    for key in ("id", "title", "status", "created"):
        if not front_matter.get(key):
            result.errors.append(f"{prefix}/spec.md 缺少 front matter 字段：{key}")

    title = front_matter.get("title", "")
    if title and _has_placeholder(title):
        result.errors.append(f"{prefix}/spec.md 的 title 仍是占位内容：{title}")

    status = front_matter.get("status", "")
    if status and status not in VALID_STATUSES:
        result.errors.append(
            f"{prefix}/spec.md 的 status 非法：{status}（允许：{', '.join(VALID_STATUSES)}）"
        )
    elif status:
        result.statuses[status] = result.statuses.get(status, 0) + 1

    if match and front_matter.get("id") and front_matter["id"] != match.group(1):
        result.errors.append(
            f"{prefix}/spec.md 的 id={front_matter['id']} 与目录编号 {match.group(1)} 不一致"
        )
    for date_key in ("created", "updated"):
        value = front_matter.get(date_key)
        if value and not _is_iso_date(value):
            result.errors.append(f"{prefix}/spec.md 的 {date_key} 不是 YYYY-MM-DD：{value}")

    ac_numbers = sorted({int(num) for num in re.findall(r"\bAC-(\d+)\b", body)})
    if not ac_numbers:
        result.errors.append(f"{prefix}/spec.md 未定义任何 AC-n 验收标准")
        return
    missing_ac = sorted(set(range(1, max(ac_numbers) + 1)) - set(ac_numbers))
    if missing_ac:
        missing_text = "、".join(f"AC-{num}" for num in missing_ac)
        result.errors.append(f"{prefix}/spec.md 的 AC 编号不连续，缺少：{missing_text}")

    # 解析 plan.md 的验收标准映射表：| AC-1 | `tests/...::Class::method` | 说明 |
    mappings: dict[int, list[str]] = {}
    for line in plan_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if not cells:
            continue
        first_cell = cells[0].replace("*", "").replace("`", "").strip()
        row_match = re.fullmatch(r"AC-(\d+)", first_cell)
        if not row_match:
            continue
        ac_number = int(row_match.group(1))
        row_text = "|".join(cells[1:])
        refs = [
            token
            for token in re.findall(r"`([^`]+)`", row_text)
            if token.startswith("tests/") and ".py" in token
        ]
        if not refs:
            result.errors.append(f"{prefix}/plan.md 的 AC-{ac_number} 没有填写测试引用")
            continue
        mappings.setdefault(ac_number, []).extend(dict.fromkeys(refs))

    for ac_number in sorted(set(mappings) - set(ac_numbers)):
        result.errors.append(f"{prefix}/plan.md 映射了 spec 中不存在的 AC-{ac_number}")

    for ac_number in ac_numbers:
        refs = mappings.get(ac_number)
        if not refs:
            if ac_number not in mappings:
                result.errors.append(f"{prefix}/plan.md 未把 AC-{ac_number} 映射到测试")
            continue
        for ref in refs:
            if status in ("active", "done"):
                error = _check_test_ref(root, ref, test_cache)
                if error:
                    result.errors.append(f"{prefix}/plan.md 的 AC-{ac_number} 映射无效：{error}")
            elif not TEST_REF_RE.fullmatch(ref):
                result.errors.append(
                    f"{prefix}/plan.md 的 AC-{ac_number} 测试引用格式不合法：{ref}"
                )

    if status in ("active", "done") and not _has_evidence(plan_text, "红"):
        result.errors.append(f"{prefix}/plan.md 缺少“红：”记录（TDD 先写失败测试并记录红灯）")
    if status == "done" and not _has_evidence(plan_text, "绿"):
        result.errors.append(f"{prefix}/plan.md 缺少“绿：”记录（测试通过后记录绿灯）")


def check_repo(root: Path) -> GateResult:
    """检查一个仓库目录，返回错误列表与统计。"""
    root = Path(root)
    result = GateResult()

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            result.errors.append(f"知识库缺少必备文件：{rel}")

    test_cache: dict[str, tuple[set[str], dict[str, set[str]], str | None]] = {}
    specs_dir = root / "specs"
    if specs_dir.is_dir():
        seen_numbers: dict[str, str] = {}
        spec_dirs = sorted(
            path
            for path in specs_dir.iterdir()
            if path.is_dir() and not path.name.startswith(("_", "."))
        )
        for spec_dir in spec_dirs:
            _validate_spec_dir(root, spec_dir, result, test_cache, seen_numbers)
    elif (root / "specs").exists():
        result.errors.append("specs 必须是目录")

    adr_dir = root / "docs" / "决策"
    if adr_dir.is_dir():
        adr_files = sorted(
            path for path in adr_dir.iterdir() if path.is_file() and ADR_FILE_RE.match(path.name)
        )
        for adr_path in adr_files:
            text = adr_path.read_text(encoding="utf-8")
            if not re.search(r"^\s*##\s+状态\s*$", text, re.M):
                result.errors.append(f"ADR 缺少“## 状态”章节：docs/决策/{adr_path.name}")
            if not re.search(r"^\s*##\s+决策\s*$", text, re.M):
                result.errors.append(f"ADR 缺少“## 决策”章节：docs/决策/{adr_path.name}")
        result.adrs = len(adr_files)

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Peek SDD/TDD 流程门禁")
    parser.add_argument("--root", default=str(ROOT), help="仓库根目录（默认当前脚本所在仓库）")
    args = parser.parse_args(argv)
    result = check_repo(Path(args.root))
    if result.errors:
        print(f"流程门禁未通过（{len(result.errors)} 项）：")
        for error in result.errors:
            print(f"  - {error}")
        return 1
    status_text = " / ".join(f"{key} {value}" for key, value in sorted(result.statuses.items())) or "无"
    print(f"流程门禁通过：{result.specs} 个 spec（{status_text}），{result.adrs} 个 ADR。")
    return 0


if __name__ == "__main__":
    sys.exit(main())