"""Strict AST security guard for AI-generated scenes.py before execution."""

import ast

ALLOWED_IMPORTS = frozenset({"math", "random", "colorsys", "numpy", "pixel_engine"})
FORBIDDEN_CALLS = frozenset({
    "open", "eval", "exec", "compile", "__import__", "input", "breakpoint",
    "getattr", "setattr", "delattr", "globals", "locals", "vars", "dir", "memoryview",
})
FORBIDDEN_NAMES = frozenset({
    "__builtins__", "__import__", "__loader__", "__spec__", "__subclasses__",
    "__class__", "__bases__", "__mro__", "__globals__", "__code__",
})


def validate_generated_scenes_code(source_code: str, require_build_router: bool = True) -> tuple[bool, str]:
    """Validate AI-generated Python source with strict AST allowlist.

    Returns `(True, "")` if safe and structurally valid, else `(False, reason)`.
    """
    if not source_code or len(source_code.strip()) < 80:
        return False, "生成的代码过短或为空。"
    if len(source_code) > 160_000:
        return False, "生成的代码超出长度上限（160KB）。"

    try:
        tree = ast.parse(source_code)
    except SyntaxError as exc:
        return False, f"Python 语法错误 (line {exc.lineno}): {exc.msg}"

    has_build_router = False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_mod = alias.name.split(".")[0]
                if root_mod not in ALLOWED_IMPORTS:
                    return False, f"禁止导入模块: {alias.name}（仅允许 {sorted(ALLOWED_IMPORTS)}）"
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                return False, "禁止使用相对导入。"
            root_mod = (node.module or "").split(".")[0]
            if root_mod not in ALLOWED_IMPORTS:
                return False, f"禁止从模块导入: {node.module}（仅允许 {sorted(ALLOWED_IMPORTS)}）"
        elif isinstance(node, ast.FunctionDef):
            if node.name == "build_router":
                has_build_router = True
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                return False, f"禁止调用危险内建函数: {node.func.id}()"
        elif isinstance(node, ast.Name):
            if node.id in FORBIDDEN_NAMES:
                return False, f"禁止访问受限标识符: {node.id}"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__") and node.attr.endswith("__"):
                return False, f"禁止访问双下划线魔术属性: .{node.attr}"

    if require_build_router and not has_build_router:
        return False, "缺少必需的入口函数 `build_router()`。"

    return True, ""
