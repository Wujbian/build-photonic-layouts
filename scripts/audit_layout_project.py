#!/usr/bin/env python3
"""Read-only structural audit for a PDK -> device -> system layout project.

The script uses only the Python standard library.  It does not import project
modules, activate a PDK, open a viewer, or write GDS files.
"""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable


LIBRARIES = ("NEW_module_library", "NEW_system_library")
PROJECT_PREFIXES = ("NEW_module_library", "NEW_system_library", "Device_module_library")
SIDE_EFFECT_CALLS = {"mkdir", "show", "write_gds"}


@dataclass
class FileAudit:
    path: str
    layer: str
    factories: list[str]
    project_dependencies: list[str]
    pdk_imports: list[str]
    has_main_guard: bool
    top_level_component_names: list[str]
    top_level_side_effects: list[str]
    risky_fixed_component_names: list[str]
    expected_gds_exists: bool
    parse_error: str | None = None


def dotted_name(node: ast.AST | None) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = dotted_name(node.value)
        return f"{left}.{node.attr}" if left else node.attr
    return ""


def call_leaf(call: ast.Call) -> str:
    return dotted_name(call.func).rsplit(".", 1)[-1]


def constant_string_arg(call: ast.Call) -> str | None:
    if call.args and isinstance(call.args[0], ast.Constant):
        value = call.args[0].value
        return value if isinstance(value, str) else None
    return None


def is_main_guard(node: ast.AST) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    test = node.test
    return (
        isinstance(test.left, ast.Name)
        and test.left.id == "__name__"
        and len(test.ops) == 1
        and isinstance(test.ops[0], ast.Eq)
        and len(test.comparators) == 1
        and isinstance(test.comparators[0], ast.Constant)
        and test.comparators[0].value == "__main__"
    )


def iter_calls_outside_functions(node: ast.AST) -> Iterable[ast.Call]:
    """Yield calls below *node* without descending into function/class bodies."""

    if isinstance(node, ast.Call):
        yield node
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
        return
    for child in ast.iter_child_nodes(node):
        yield from iter_calls_outside_functions(child)


def decorated_with_gf_cell(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(dotted_name(item).endswith("gf.cell") for item in function.decorator_list)


def fixed_components_in_function(function: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Return fixed cell names assigned in a factory but not returned by it."""

    assigned: dict[str, str] = {}
    returned_names: set[str] = set()
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            if call_leaf(node.value) != "Component":
                continue
            cell_name = constant_string_arg(node.value)
            if cell_name is None:
                continue
            for target in node.targets:
                if isinstance(target, ast.Name):
                    assigned[target.id] = cell_name
        elif isinstance(node, ast.Return) and isinstance(node.value, ast.Name):
            returned_names.add(node.value.id)
    return sorted({name for variable, name in assigned.items() if variable not in returned_names})


def imported_modules(tree: ast.Module) -> list[str]:
    modules: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.append(node.module)
        elif isinstance(node, ast.Import):
            modules.extend(alias.name for alias in node.names)
    return sorted(set(modules))


def expected_gds(path: Path) -> Path:
    module_root = path.parents[1]
    return module_root / "GDS" / f"{module_root.name}.gds"


def audit_file(root: Path, path: Path, layer: str) -> FileAudit:
    relative = path.relative_to(root).as_posix()
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as exc:
        return FileAudit(
            path=relative,
            layer=layer,
            factories=[],
            project_dependencies=[],
            pdk_imports=[],
            has_main_guard=False,
            top_level_component_names=[],
            top_level_side_effects=[],
            risky_fixed_component_names=[],
            expected_gds_exists=expected_gds(path).is_file(),
            parse_error=str(exc),
        )

    imports = imported_modules(tree)
    factories: list[str] = []
    risky: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and decorated_with_gf_cell(node):
            factories.append(node.name)
            risky.extend(fixed_components_in_function(node))

    top_component_names: list[str] = []
    top_side_effects: list[str] = []
    for statement in tree.body:
        if is_main_guard(statement):
            continue
        for call in iter_calls_outside_functions(statement):
            leaf = call_leaf(call)
            if leaf == "Component":
                top_component_names.append(constant_string_arg(call) or "<dynamic>")
            if leaf in SIDE_EFFECT_CALLS:
                top_side_effects.append(leaf)

    return FileAudit(
        path=relative,
        layer=layer,
        factories=sorted(factories),
        project_dependencies=[
            item for item in imports if item.startswith(PROJECT_PREFIXES)
        ],
        pdk_imports=[item for item in imports if item.startswith("pdk_library")],
        has_main_guard=any(is_main_guard(node) for node in tree.body),
        top_level_component_names=sorted(set(top_component_names)),
        top_level_side_effects=sorted(set(top_side_effects)),
        risky_fixed_component_names=sorted(set(risky)),
        expected_gds_exists=expected_gds(path).is_file(),
    )


def discover(root: Path) -> list[FileAudit]:
    results: list[FileAudit] = []
    for library in LIBRARIES:
        base = root / library
        if not base.is_dir():
            continue
        for path in sorted(base.glob("*/PYTHON/*.py")):
            results.append(audit_file(root, path, library))
    return results


def findings(items: list[FileAudit]) -> list[str]:
    messages: list[str] = []
    for item in items:
        if item.parse_error:
            messages.append(f"ERROR {item.path}: {item.parse_error}")
        if any(dep.startswith("Device_module_library") for dep in item.project_dependencies):
            messages.append(f"WARN  {item.path}: imports Device_module_library")
        if item.risky_fixed_component_names:
            messages.append(
                f"WARN  {item.path}: fixed helper cells {item.risky_fixed_component_names}"
            )
        if item.top_level_side_effects:
            messages.append(
                f"WARN  {item.path}: import-time calls {item.top_level_side_effects}"
            )
        if item.top_level_component_names:
            messages.append(
                f"WARN  {item.path}: import-time components {item.top_level_component_names}"
            )
        if not item.factories and not item.top_level_component_names:
            messages.append(f"WARN  {item.path}: no @gf.cell factory or top-level project")
        if not item.expected_gds_exists:
            messages.append(f"WARN  {item.path}: conventional GDS file is missing")
    return messages


def print_text(items: list[FileAudit], messages: list[str]) -> None:
    module_count = sum(item.layer == "NEW_module_library" for item in items)
    system_count = sum(item.layer == "NEW_system_library" for item in items)
    print(f"Audited {len(items)} files: {module_count} modules, {system_count} systems")
    for item in items:
        factory_text = ",".join(item.factories) or "<script>"
        dependency_text = ",".join(item.project_dependencies) or "-"
        print(f"{item.layer:18s} {factory_text:36s} {item.path}")
        print(f"  depends: {dependency_text}")
    print(f"Findings: {len(messages)}")
    for message in messages:
        print(message)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_root", type=Path)
    parser.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    parser.add_argument(
        "--strict",
        action="store_true",
        help="return exit code 1 when any finding is present",
    )
    args = parser.parse_args()
    root = args.project_root.expanduser().resolve()
    items = discover(root)
    messages = findings(items)
    if args.json:
        print(
            json.dumps(
                {"root": str(root), "files": [asdict(item) for item in items], "findings": messages},
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print_text(items, messages)
    if not items:
        print("No NEW_module_library/NEW_system_library Python files found", file=sys.stderr)
        return 2
    return 1 if args.strict and messages else 0


if __name__ == "__main__":
    raise SystemExit(main())
