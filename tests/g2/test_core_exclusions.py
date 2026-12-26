"""T_I_EXCLUSIONS: no cancel/pay actions, sending only from the notifier, pinned sprite dependencies."""

import ast
import re
from pathlib import Path

import pytest

from web_support import build

SPRITES = ("reader", "core", "notifier")


def _sources(repo_root, sprite):
    return sorted((repo_root / "sprites" / sprite).rglob("*.py"))


def _imports(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.add(node.module)
    return names


def test_no_cancel_or_payment_routes(tmp_path):
    _, app, _ = build(tmp_path, sync=False)
    paths = sorted(app.openapi()["paths"])  # schema generated in-process; /openapi.json itself is not served
    assert "/api/items/{item_id}/decision" in paths
    assert not [p for p in paths if re.search(r"cancel_?now|unsubscribe|pay|checkout|billing", p, re.I)]


def test_core_never_sends_mail_or_calendar(repo_root):
    for path in _sources(repo_root, "core"):
        assert not {"smtplib", "googleapiclient"} & {n.split(".")[0] for n in _imports(path)}, path
        text = path.read_text(encoding="utf-8")
        assert "gmail.googleapis" not in text and "send_message" not in text, path


def test_reader_has_no_network_imports(repo_root):
    banned = {"socket", "ssl", "http", "urllib", "requests", "httpx", "google"}
    for path in _sources(repo_root, "reader"):
        if path.name == "netguard.py":
            continue
        assert not banned & {n.split(".")[0] for n in _imports(path)}, path


def test_notifier_sends_only_to_configured_owner(repo_root):
    text = (repo_root / "sprites" / "notifier" / "cancelby_notifier" / "deliver_mail.py").read_text(encoding="utf-8")
    assert "owner_demo_email" in text


def _pins(path):
    pins = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            assert "==" in line, f"{path}: unpinned {line}"
            name, version = line.split("==")
            pins[name.strip().lower().replace("_", "-")] = version.strip()
    return pins


@pytest.mark.parametrize("sprite", SPRITES)
def test_sprite_requirements_pinned_and_consistent_with_lock(repo_root, sprite):
    lock = _pins(repo_root / "requirements-dev.txt")
    for name, version in _pins(repo_root / "sprites" / sprite / "requirements.txt").items():
        assert lock.get(name) == version, f"{sprite}: {name}=={version} not in requirements-dev.txt"


def test_no_secrets_committed_in_sprite_configs(repo_root):
    automation = (repo_root / "sprites" / "notifier" / "automation.json").read_text(encoding="utf-8")
    assert not re.search(r"(?i)(api[_-]?key|secret|token)\"\s*:\s*\"[^\"$]{12,}", automation)
