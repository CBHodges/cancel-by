"""Governance gate: schema validation, short-code limits, secret scan and ownership/layout checks.

Usage:
    python scripts/check_governance.py [--root PATH]

Exits 0 only when every check reports zero violations. Secret findings show path:line and the
rule name, never the matched value.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import gov_files  # noqa: E402
import gov_freeze  # noqa: E402
import gov_layout  # noqa: E402
import gov_schema  # noqa: E402
import gov_secrets  # noqa: E402
import gov_shortcode  # noqa: E402

CHECKS = ("schema", "freeze", "shortcode", "secret", "layout")


def collect(root):
    """Run every check; return (violations, warnings, governed file count)."""
    root = Path(root)
    if not (root / gov_files.POLICY_PATH).is_file():
        return [("layout", gov_files.POLICY_PATH, "governance policy is missing")], [], 0
    policy = gov_files.load_policy(root)
    files = gov_files.repo_files(root, tuple(policy.get("scan_skip_dirs", gov_files.DEFAULT_SKIP_DIRS)))
    short_violations, warnings = gov_shortcode.run(root, files, policy)
    violations = (gov_schema.run(root) + gov_freeze.run(root, policy) + short_violations
                  + gov_secrets.run(root, files) + gov_layout.run(root, files, policy))
    return violations, warnings, len(files)


def report(violations, warnings, file_count, out=sys.stdout):
    """Print findings and a per-check summary; return the process exit code."""
    for check, location, message in violations:
        print(f"VIOLATION [{check}] {location}: {message}", file=out)
    for check, location, message in warnings:
        print(f"warning   [{check}] {location}: {message}", file=out)
    counts = {name: sum(1 for v in violations if v[0] == name) for name in CHECKS}
    summary = ", ".join(f"{name}={count}" for name, count in counts.items())
    print(f"governed files: {file_count}", file=out)
    print(f"secret-scan hits: {counts['secret']}", file=out)
    print(f"summary: {summary}; warnings={len(warnings)}", file=out)
    print(f"governance: {'PASS' if not violations else 'FAIL'} ({len(violations)} violation(s))", file=out)
    return 0 if not violations else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    return report(*collect(args.root))


if __name__ == "__main__":
    sys.exit(main())
