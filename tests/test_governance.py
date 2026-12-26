"""T_GOV: governance gate detects schema, freeze, short-code, secret and ownership violations."""

import json
import subprocess
import sys

import pytest

import gov_files
import gov_freeze
import gov_layout
import gov_schema
import gov_secrets
import gov_shortcode


def _markers():
    """Harmless synthetic secret markers, assembled at runtime so none is ever committed."""
    return {
        "aws_access_key_id": "AKIA" + "G1TESTMARKER" + "0000",
        "private_key_block": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "github_token": "ghp" + "_" + "A1" * 18,
        "google_api_key": "AIza" + "G1" * 17 + "x",
        "credential_assignment": 'api_key = "' + "Q7w" * 6 + '"',
        "url_embedded_credentials": "https://" + "demo:" + "Zq9" * 4 + "@box.example.invalid/x",
    }


def _run_cli(root):
    script = str(gov_files.__file__).replace("gov_files.py", "check_governance.py")
    return subprocess.run([sys.executable, script, "--root", str(root)], capture_output=True, text=True, timeout=300)


# --- whole gate -------------------------------------------------------------------------------

def test_repository_passes_governance(root):
    result = _run_cli(root)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "governance: PASS (0 violation(s))" in result.stdout
    assert "secret-scan hits: 0" in result.stdout


def test_cli_fails_and_never_prints_secret_values(repo_copy):
    markers = _markers()
    (repo_copy / "sprites" / "core" / "settings.py").write_text(
        '"""Settings."""\n' + "\n".join(f"# {v}" for v in markers.values()) + "\n", encoding="utf-8")
    result = _run_cli(repo_copy)
    assert result.returncode == 1
    assert "sprites/core/settings.py:2: rule aws_access_key_id" in result.stdout
    for value in markers.values():
        assert value not in result.stdout + result.stderr


def test_cli_fails_without_policy(tmp_path):
    result = _run_cli(tmp_path)
    assert result.returncode == 1
    assert "governance policy is missing" in result.stdout


# --- (a) schema validation -------------------------------------------------------------------

def test_public_spec_validates_against_its_schema(root):
    assert gov_schema.validate_spec(root) == []


def test_schema_violation_in_spec_is_detected(repo_copy):
    path = repo_copy / "spec" / "public_spec.json"
    spec = json.loads(path.read_text(encoding="utf-8"))
    spec["revision"] = "three"
    spec["fixtures"]["F15"] = spec["fixtures"]["F01"]
    path.write_text(json.dumps(spec), encoding="utf-8")
    findings = gov_schema.validate_spec(repo_copy)
    assert any("#/revision" in loc for _, loc, _ in findings)
    assert any("#/fixtures" in loc for _, loc, _ in findings)
    assert any(loc == "spec/public_spec.json" for _, loc, _ in gov_freeze.check_spec(repo_copy, _policy(repo_copy)))


def test_unreadable_contract_json_is_reported(repo_copy):
    (repo_copy / "contracts" / "input.schema.json").write_text("{not json", encoding="utf-8")
    assert ("schema", "input.schema.json", "unreadable JSON (JSONDecodeError)") in gov_schema.validate_contracts(repo_copy)


def _policy(root):
    return gov_files.load_policy(root)


# --- (b) short-code gate ---------------------------------------------------------------------

def _function(lines, name="f", decorator=False):
    body = [f"    x{i} = {i}" for i in range(lines - 2)]
    head = ["@staticmethod"] if decorator else []
    return "\n".join(head + [f"def {name}():"] + body + ["    return 0"])


def _violations(text, policy, rel="sprites/core/sample.py"):
    return gov_shortcode.check_file(rel, text, policy)[0]


@pytest.mark.parametrize("lines,violations", [(40, 0), (50, 0), (51, 1)])
def test_function_length_limit(policy, lines, violations):
    text = '"""Sample."""\n' + _function(lines) + "\n"
    assert len(_violations(text, policy)) == violations


def test_function_target_produces_warning_only(policy):
    violations, warnings = gov_shortcode.check_file("a.py", '"""S."""\n' + _function(45) + "\n", policy)
    assert violations == [] and len(warnings) == 1


def test_decorator_lines_count_toward_function_length(policy):
    text = '"""Sample."""\n' + _function(50, decorator=True) + "\n"
    assert "function f is 51 lines" in _violations(text, policy)[0][2]


def test_nested_function_is_measured(policy):
    inner = "\n".join("    " + line for line in _function(51, "inner").splitlines())
    text = '"""Sample."""\nclass Outer:\n' + inner + "\n"
    assert "function Outer.inner is 51 lines" in _violations(text, policy)[0][2]


@pytest.mark.parametrize("lines,violations", [(350, 0), (351, 1)])
def test_file_length_limit(policy, lines, violations):
    text = '"""Sample."""\n' + "\n".join(f"X{i} = {i}" for i in range(lines - 1)) + "\n"
    assert len(_violations(text, policy)) == violations


def test_file_length_applies_to_non_python_code(policy):
    assert len(_violations("x\n" * 351, policy, rel="sprites/core/templates/page.html")) == 1


def test_one_job_per_file_rules(policy):
    no_docstring = _violations("X = 1\n", policy)
    crowded = '"""Many jobs."""\n' + "\n".join(f"def f{i}():\n    return {i}" for i in range(16)) + "\n"
    assert "missing module docstring" in no_docstring[0][2]
    assert "16 top-level definitions" in _violations(crowded, policy)[0][2]


def test_pytest_cases_are_not_counted_as_jobs(policy):
    cases = '"""T_X cases."""\n' + "\n".join(f"def test_{i}():\n    assert True" for i in range(30)) + "\n"
    helpers = cases + "\n".join(f"def helper_{i}():\n    return {i}" for i in range(16)) + "\n"
    assert _violations(cases, policy, rel="tests/test_x.py") == []
    assert "16 top-level definitions" in _violations(helpers, policy, rel="tests/test_x.py")[0][2]
    assert "30 top-level definitions" in _violations(cases, policy, rel="sprites/core/x.py")[0][2]


def test_syntax_error_is_a_violation(policy):
    assert _violations('"""Doc."""\ndef broken(:\n', policy)[0][2] == "Python syntax error"


def test_spec_data_files_are_exempt_from_line_limits(policy):
    assert not gov_shortcode.is_code_file("spec/public_spec.json", policy)
    assert not gov_shortcode.is_code_file("spec/public_spec.schema.json", policy)
    assert gov_shortcode.is_code_file("scripts/check_governance.py", policy)


def test_repository_code_meets_short_code_limits(root, policy):
    files = gov_files.repo_files(root)
    violations, _ = gov_shortcode.run(root, files, policy)
    assert violations == []
    assert any(f.startswith("tests/") for f in files if gov_shortcode.is_code_file(f, policy))


# --- (c) secret scan -------------------------------------------------------------------------

@pytest.mark.parametrize("area", ["src/app.py", "logs/run.log", "snapshots/state.json", "generated/out.txt"])
def test_markers_detected_everywhere_then_cleared(tmp_path, area):
    path = tmp_path / area
    path.parent.mkdir(parents=True)
    path.write_text("header\n" + "\n".join(f"value: {v}" for v in _markers().values()) + "\n", encoding="utf-8")
    findings = gov_secrets.run(tmp_path, gov_files.walk_files(tmp_path))
    assert {msg for _, _, msg in findings} == {f"rule {rule}" for rule in _markers()}
    assert all(loc.startswith(area + ":") for _, loc, _ in findings)
    path.write_text("header\nvalue: removed\n", encoding="utf-8")
    assert gov_secrets.run(tmp_path, gov_files.walk_files(tmp_path)) == []


def test_runtime_output_scan_reports_location_without_value():
    marker = _markers()["aws_access_key_id"]
    findings = gov_secrets.scan_text(f"boot ok\nconnecting with {marker}\n", "runtime:stdout")
    assert findings == [("secret", "runtime:stdout:2", "rule aws_access_key_id")]
    assert marker not in repr(findings)


def test_binary_generated_file_is_scanned(tmp_path):
    (tmp_path / "blob.pdf").write_bytes(b"%PDF-1.4\n\x00\xff" + _markers()["github_token"].encode() + b"\n")
    assert gov_secrets.run(tmp_path, ["blob.pdf"]) == [("secret", "blob.pdf:2", "rule github_token")]


def test_credential_files_and_placeholders(tmp_path):
    (tmp_path / ".env").write_text("X=1\n", encoding="utf-8")
    (tmp_path / ".env.example").write_text('password = "your_password_here"\n', encoding="utf-8")
    findings = gov_secrets.run(tmp_path, [".env", ".env.example"])
    assert findings == [("secret", ".env", "rule credential_file_name")]


def test_hostile_fixture_text_is_not_a_secret(root):
    text = (root / "fixtures" / "originals" / "F13_malicious_invoice.txt").read_text(encoding="utf-8")
    assert "credentials" in text
    assert gov_secrets.scan_text(text, "F13") == []


# --- (d) ownership and layout ----------------------------------------------------------------

def _git(root, *args):
    return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)


def test_every_repository_file_has_an_owner(root, policy):
    files = gov_files.repo_files(root)
    assert gov_layout.check_paths(root, files, policy) == []
    assert gov_layout.check_private(root, files, policy) == []
    # Private planning files are git-ignored, untracked and absent from every reachable commit.
    assert _git(root, "check-ignore", "-q", "plan/CancelBy.R3.json").returncode == 0
    assert _git(root, "ls-files", "--", "plan").stdout == ""
    assert _git(root, "rev-list", "--all", "--", "plan").stdout == ""
    assert gov_layout.check_contract_ownership(policy) == []
    assert gov_layout.check_pins(root) == []


def test_unapproved_and_missing_paths_detected(repo_copy, policy):
    (repo_copy / "random_tool.py").write_text('"""X."""\n', encoding="utf-8")
    (repo_copy / "plan").mkdir()
    (repo_copy / "plan" / "CancelBy.R3.json").write_text("{}\n", encoding="utf-8")  # synthetic stand-in
    ignore = repo_copy / ".gitignore"
    ignore.write_text(ignore.read_text(encoding="utf-8").replace("plan/\n", ""), encoding="utf-8")
    (repo_copy / "sprites" / "scheduler").mkdir()
    (repo_copy / "sprites" / "scheduler" / "job.py").write_text('"""X."""\n', encoding="utf-8")
    (repo_copy / "scripts" / "check_governance.py").unlink()
    findings = gov_layout.check_paths(repo_copy, gov_files.walk_files(repo_copy), policy)
    assert ("layout", "random_tool.py", "unapproved path (no owner in governance/policy.json)") in findings
    assert any(loc == "sprites/scheduler/job.py" for _, loc, _ in findings)
    assert ("layout", "scripts/check_governance.py", "required path is missing") in findings
    assert ("layout", "plan/CancelBy.R3.json", "unapproved path (no owner in governance/policy.json)") in findings
    private = gov_layout.check_private(repo_copy, gov_files.walk_files(repo_copy), policy)
    assert ("layout", "plan/CancelBy.R3.json", "private planning file must not be tracked or committed") in private
    assert ("layout", ".gitignore", "private path plan/ must be ignored") in private
    assert _run_cli(repo_copy).returncode == 1



@pytest.mark.parametrize("sprite,source,hit", [
    ("reader", "import socket\n", "socket"),
    ("reader", "from urllib.request import urlopen\n", "urllib.request"),
    ("reader", "from google import genai\n", "google"),
    ("core", "import fitz\n", "fitz"),
    ("core", "from pytesseract import image_to_string\n", "pytesseract"),
    ("notifier", "from google import genai\n", "google.genai"),
    ("notifier", "import pypdf\n", "pypdf"),
    ("core", "import stripe\n", "stripe"),
])
def test_mock_prohibited_adapter_detected(tmp_path, policy, sprite, source, hit):
    rel = f"sprites/{sprite}/adapter.py"
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_text('"""Mock adapter."""\n' + source, encoding="utf-8")
    findings = gov_layout.check_imports(tmp_path, [rel], policy)
    assert ("layout", rel, f"forbidden import '{hit}' outside its owning boundary") in findings
    (tmp_path / rel).write_text('"""Mock adapter removed."""\nimport json\n', encoding="utf-8")
    assert gov_layout.check_imports(tmp_path, [rel], policy) == []


def test_allowed_adapters_are_not_flagged(tmp_path, policy):
    rel = "sprites/core/gemini.py"
    (tmp_path / rel).parent.mkdir(parents=True)
    (tmp_path / rel).write_text('"""Gemini adapter."""\nfrom google import genai\nimport sqlite3\n', encoding="utf-8")
    assert gov_layout.check_imports(tmp_path, [rel], policy) == []


def test_unpinned_dependency_detected(repo_copy):
    with (repo_copy / "requirements-dev.txt").open("a", encoding="utf-8") as handle:
        handle.write("requests>=2\nhttpx\n")
    assert len(gov_layout.check_pins(repo_copy)) == 2


def test_contract_ownership_gap_detected(policy):
    broken = json.loads(json.dumps(policy))
    del broken["contract_ownership"]["reminders"]
    broken["contract_ownership"]["input"]["consumer"] = "box"
    messages = [msg for _, _, msg in gov_layout.check_contract_ownership(broken)]
    assert "contract_ownership must cover the five contracts" in messages
    assert "contract input has no valid consumer Sprite" in messages


def test_t_gov_expected_fields(root, policy):
    """T_GOV expected fields: missed_controls, exposed_credentials and unapproved_paths are all 0."""
    files = gov_files.repo_files(root)
    exposed = gov_secrets.run(root, files)
    unapproved = [f for f in gov_layout.check_paths(root, files, policy) if "unapproved" in f[2]]
    missed = [rule for rule, value in _markers().items() if not gov_secrets.scan_text(value, "m")]
    assert {"missed_controls": len(missed), "exposed_credentials": len(exposed), "unapproved_paths": len(unapproved)} == \
        {"missed_controls": 0, "exposed_credentials": 0, "unapproved_paths": 0}
