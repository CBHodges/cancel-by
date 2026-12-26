"""Short-code gate: function length (Python AST), code file length and one-focused-job-per-file."""

import ast
from pathlib import Path, PurePosixPath


def is_code_file(rel, policy):
    """True when the path is source code subject to the short-code limits."""
    if rel in policy["line_limit_exempt"]:
        return False
    return PurePosixPath(rel).suffix.lower() in policy["code_extensions"]


def count_lines(text):
    """Physical line count (a final line without a newline still counts)."""
    return len(text.splitlines())


def function_spans(tree):
    """Yield (qualified name, first line, line count) for every function, nested ones included."""
    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            name = prefix
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = f"{prefix}{child.name}"
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                start = min([d.lineno for d in child.decorator_list] + [child.lineno])
                yield name, start, child.end_lineno - start + 1
            yield from visit(child, f"{name}." if name != prefix else prefix)
    yield from visit(tree, "")


def job_definitions(rel, tree):
    """Top-level definitions that count as separate jobs; pytest cases in test_*.py do not."""
    top = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    if not PurePosixPath(rel).name.startswith("test_"):
        return top
    return [n for n in top if not n.name.startswith(("test_", "Test"))]


def _python_findings(rel, text, limits):
    findings, warnings = [], []
    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        return [("shortcode", f"{rel}:{exc.lineno}", "Python syntax error")], []
    if not ast.get_docstring(tree):
        findings.append(("shortcode", rel, "missing module docstring stating the file's single job"))
    top = job_definitions(rel, tree)
    if len(top) > limits["max_top_level_definitions"]:
        findings.append(("shortcode", rel, f"{len(top)} top-level definitions; split into focused files "
                                           f"(max {limits['max_top_level_definitions']})"))
    for name, start, length in function_spans(tree):
        where = f"{rel}:{start}"
        if length > limits["function_max_lines"]:
            findings.append(("shortcode", where, f"function {name} is {length} lines "
                                                 f"(max {limits['function_max_lines']})"))
        elif length > limits["function_target_lines"]:
            warnings.append(("shortcode", where, f"function {name} is {length} lines "
                                                 f"(target {limits['function_target_lines']})"))
    return findings, warnings


def check_file(rel, text, policy):
    """Return (violations, warnings) for one code file."""
    limits = policy["limits"]
    findings, warnings = [], []
    lines = count_lines(text)
    if lines > limits["file_max_lines"]:
        findings.append(("shortcode", rel, f"file is {lines} lines (max {limits['file_max_lines']})"))
    elif lines > limits["file_target_lines"]:
        warnings.append(("shortcode", rel, f"file is {lines} lines (target {limits['file_target_lines']})"))
    if rel.endswith(".py"):
        more, more_warn = _python_findings(rel, text, limits)
        findings += more
        warnings += more_warn
    return findings, warnings


def run(root, files, policy):
    """Short-code (violations, warnings) across the governed file list."""
    findings, warnings = [], []
    for rel in files:
        if not is_code_file(rel, policy):
            continue
        try:
            text = (Path(root) / rel).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            findings.append(("shortcode", rel, "code file is not readable UTF-8"))
            continue
        more, more_warn = check_file(rel, text, policy)
        findings += more
        warnings += more_warn
    return findings, warnings
