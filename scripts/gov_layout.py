"""Ownership and file-layout check: approved and private paths, required files, Sprite import boundaries, pins."""

import ast
from pathlib import Path, PurePosixPath

CONTRACT_NAMES = ("input", "reader", "failure", "verified", "reminders")
LOCK_FILE = "requirements-dev.txt"


def owner_of(rel, ownership):
    """Owner for a path, or None when no approved path covers it."""
    for prefix, owner in ownership.items():
        if rel == prefix or (prefix.endswith("/") and rel.startswith(prefix)):
            return owner
    return None


def check_paths(root, files, policy):
    """Every file must have an owner; every required path must exist."""
    findings = [("layout", rel, "unapproved path (no owner in governance/policy.json)")
                for rel in files if owner_of(rel, policy["ownership"]) is None]
    present = set(files)
    for rel in policy["required_paths"]:
        if rel not in present and not (Path(root) / rel).is_file():
            findings.append(("layout", rel, "required path is missing"))
    return findings


def _ignored_lines(root):
    path = Path(root) / ".gitignore"
    return set(path.read_text(encoding="utf-8").splitlines()) if path.is_file() else set()


def check_private(root, files, policy):
    """Private planning paths must be git-ignored and no file under them may be governed or tracked."""
    findings = []
    ignored = _ignored_lines(root)
    for prefix in policy.get("private_paths", []):
        if prefix not in ignored and "/" + prefix not in ignored:
            findings.append(("layout", ".gitignore", f"private path {prefix} must be ignored"))
        findings += [("layout", rel, "private planning file must not be tracked or committed")
                     for rel in files if rel.startswith(prefix)]
    return findings


def check_contract_ownership(policy):
    """Each frozen contract has exactly one producer and consumer Sprite."""
    owners = policy.get("contract_ownership", {})
    findings = []
    if set(owners) != set(CONTRACT_NAMES):
        findings.append(("layout", "governance/policy.json", "contract_ownership must cover the five contracts"))
    for name, entry in sorted(owners.items()):
        for role in ("producer", "consumer"):
            if entry.get(role) not in policy["sprites"]:
                findings.append(("layout", "governance/policy.json", f"contract {name} has no valid {role} Sprite"))
    return findings


def imported_modules(text):
    """Absolute module names imported by Python source."""
    names = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.append(node.module)
            names += [f"{node.module}.{alias.name}" for alias in node.names]
    return names


def _forbidden_hits(modules, forbidden):
    return sorted({m for m in modules for f in forbidden if m == f or m.startswith(f + ".")})


def check_imports(root, files, policy):
    """Sprites may not import adapters outside their boundary (e.g. network in the reader)."""
    findings = []
    for rel in files:
        parts = PurePosixPath(rel).parts
        if not rel.endswith(".py"):
            continue
        forbidden = list(policy["global_forbidden_imports"])
        if len(parts) > 2 and parts[0] == "sprites" and parts[1] in policy["sprites"]:
            forbidden += policy["sprites"][parts[1]]["forbidden_imports"]
        try:
            modules = imported_modules((Path(root) / rel).read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue  # reported by the short-code gate
        for hit in _forbidden_hits(modules, forbidden):
            findings.append(("layout", rel, f"forbidden import '{hit}' outside its owning boundary"))
    return findings


def check_pins(root):
    """Dependencies must be pinned exactly (name==version)."""
    path = Path(root) / LOCK_FILE
    if not path.is_file():
        return []  # absence is reported by the required-path check
    findings = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        spec = line.split("#", 1)[0].strip()
        if spec and ("==" not in spec or any(op in spec for op in (">", "<", "~=", "!="))):
            findings.append(("layout", f"{LOCK_FILE}:{number}", "dependency is not pinned with =="))
    return findings


def run(root, files, policy):
    """All layout findings for a repository root."""
    return (check_paths(root, files, policy) + check_private(root, files, policy) + check_contract_ownership(policy)
            + check_imports(root, files, policy) + check_pins(root))
