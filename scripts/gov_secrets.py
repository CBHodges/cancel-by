"""Secret scan for code, logs, snapshots and generated files. Reports locations and rule names only.

Matched values are never returned, printed or logged; findings carry path:line and the rule id.
"""

import re
from pathlib import Path, PurePosixPath

MAX_SCAN_BYTES = 25 * 1024 * 1024

PATTERNS = {
    "aws_access_key_id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "private_key_block": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    "github_token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,})"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_\-]{35}"),
    "google_oauth_client_secret": re.compile(r"\bGOCSPX-[A-Za-z0-9_\-]{20,}"),
    "google_oauth_access_token": re.compile(r"\bya29\.[0-9A-Za-z_\-]{20,}"),
    "slack_token": re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}"),
    "anthropic_api_key": re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}"),
    "openai_style_key": re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{32,}"),
    "stripe_live_key": re.compile(r"\b[rs]k_live_[0-9A-Za-z]{20,}"),
    "fly_token": re.compile(r"\b(?:FlyV1 fm[12]_|fm[12]_)[A-Za-z0-9_\-+/=]{20,}"),
    "jwt": re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}"),
    "url_embedded_credentials": re.compile(r"\b[a-z][a-z0-9+.\-]*://[^\s/:@\"']+:([^\s/@\"']{6,})@"),
    "credential_assignment": re.compile(
        r"(?i)\b(?:api[_-]?key|secret[_-]?key|client[_-]?secret|access[_-]?token|refresh[_-]?token"
        r"|auth[_-]?token|developer[_-]?token|password|passwd|private[_-]?key)\b[\"']?\s*[:=]\s*"
        r"[\"']([^\"'\s]{12,})[\"']"),
}

PLACEHOLDER_HINTS = ("example", "placeholder", "changeme", "redacted", "xxxx", "dummy", "your_",
                     "your-", "<", "${", "{{", "os.environ", "getenv")

SECRET_FILE_NAMES = {".env", "id_rsa", "id_ed25519", "credentials.json", "service_account.json",
                     ".netrc", ".npmrc", ".pypirc"}
SECRET_FILE_SUFFIXES = {".pem", ".key", ".p12", ".pfx", ".jks"}


def _is_placeholder(value):
    lowered = value.lower()
    return any(hint in lowered for hint in PLACEHOLDER_HINTS) or len(set(value)) <= 2


def scan_text(text, label):
    """Scan text (file content, log output, runtime capture); return (rule, location) findings."""
    findings = []
    for number, line in enumerate(text.splitlines(), start=1):
        for rule, pattern in PATTERNS.items():
            for match in pattern.finditer(line):
                value = match.group(match.lastindex or 0)
                if pattern.groups and _is_placeholder(value):
                    continue
                findings.append(("secret", f"{label}:{number}", f"rule {rule}"))
                break
    return findings


def secret_file_finding(rel):
    """Flag files whose name alone marks them as credential stores."""
    name = PurePosixPath(rel).name
    if name in SECRET_FILE_NAMES or name.startswith(".env.") or PurePosixPath(rel).suffix in SECRET_FILE_SUFFIXES:
        if not name.endswith(".example"):
            return [("secret", rel, "rule credential_file_name")]
    return []


def scan_file(root, rel):
    """Scan one file (binary-safe); oversize files are reported rather than silently skipped."""
    path = Path(root) / rel
    if path.stat().st_size > MAX_SCAN_BYTES:
        return [("secret", rel, "rule file_too_large_to_scan")]
    text = path.read_bytes().decode("utf-8", errors="replace")
    return secret_file_finding(rel) + scan_text(text, rel)


def run(root, files):
    """Secret findings across the governed file list."""
    findings = []
    for rel in files:
        findings += scan_file(root, rel)
    return findings
