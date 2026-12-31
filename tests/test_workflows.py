# SPDX-License-Identifier: AGPL-3.0-only
"""Release workflow and public-document checks (signing, draft releases, pinned actions)."""
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def test_release_workflow_has_no_signpath_steps():
    t = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "signpath" not in t.lower()
    assert "signed-exe" not in t.lower()


def test_release_workflow_pins_every_action_to_a_full_commit_id():
    t = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    refs = re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@(\S+)", t)
    assert refs, "no uses: lines found"
    for action, ref in refs:
        assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{action}@{ref} is not a full commit id"


def test_release_workflow_creates_drafts():
    t = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    lines = [l for l in t.splitlines() if "gh release create" in l]
    assert lines
    for line in lines:
        assert "--draft" in line, line


def test_code_signing_policy_says_which_versions_are_signed():
    t = (ROOT / "CODE_SIGNING_POLICY.md").read_text(encoding="utf-8").lower()
    assert "the windows program is signed from v0.8.2, and the installer from v0.9.0" in t
    assert "v0.8.1 and earlier are unsigned" in t
    assert "pending" not in t
    assert "signpath foundation make" not in t


def test_cla_has_no_signpath_sentence():
    t = (ROOT / "CLA.md").read_text(encoding="utf-8")
    assert "signpath" not in t.lower()


def test_platform_matrix_signing_row_is_not_pending():
    t = (ROOT / "docs" / "PLATFORM_MATRIX.md").read_text(encoding="utf-8")
    rows = [l for l in t.splitlines() if l.startswith("| Signing |")]
    assert rows
    assert "unsigned" in rows[0].lower() and "pending" not in rows[0].lower()


def test_ci_workflow_pins_every_action_to_a_full_commit_id():
    t = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    refs = re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@(\S+)", t)
    assert refs, "no uses: lines found"
    for action, ref in refs:
        assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{action}@{ref} is not a full commit id"


def test_platform_matrix_has_no_incidents_section():
    t = (ROOT / "docs" / "PLATFORM_MATRIX.md").read_text(encoding="utf-8")
    assert "incident" not in t.lower()


def test_docs_do_not_claim_no_network_without_the_model_download():
    old_claims = (
        "no network code anywhere",
        "no network code, no telemetry. (yes)",
        "no network code, no telemetry, no cloud",
        "makes no network connections at runtime",
        "makes no network connections, has no telemetry",
        "there is no network code",
    )
    for name in ("README.md", "SECURITY.md", "CODE_SIGNING_POLICY.md",
                 "docs/DATA_MAP.md", "docs/ARCHITECTURE.md", "docs/THREAT_MODEL.md"):
        t = (ROOT / name).read_text(encoding="utf-8").lower()
        for claim in old_claims:
            assert claim not in t, f"{name} still has the unqualified claim: {claim!r}"
        assert ("hugging face" in t or "huggingface" in t), f"{name} does not name the model source"
        assert "first use" in t or "first-use" in t or "first time" in t, \
            f"{name} does not say the model is downloaded on first use"
        assert "local_files_only" in t or "local cache first" in t, \
            f"{name} does not say the model is loaded from the local cache first"


def test_docs_do_not_claim_signed_linux_packages():
    for name in ("CODE_SIGNING_POLICY.md", "docs/PLATFORM_MATRIX.md", "docs/ROADMAP.md"):
        t = (ROOT / name).read_text(encoding="utf-8").lower()
        assert "signed apt" not in t, name


# --- release workflow: artifact attestation in a separate release job -----------------

def _release_workflow_text():
    return (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")


def _job_section(text, name):
    m = re.search(rf"(?m)^  {re.escape(name)}:\s*$", text)
    assert m, f"job {name!r} not found"
    rest = text[m.end():]
    nxt = re.search(r"(?m)^  [A-Za-z0-9_-]+:\s*$", rest)
    return rest[:nxt.start()] if nxt else rest


def test_release_workflow_top_permissions_are_only_contents_read():
    t = _release_workflow_text()
    m = re.search(r"(?m)^permissions:\s*\n((?:[ \t]+.*\n?)*)", t)
    assert m, "top-level permissions block not found"
    entries = [line.strip() for line in m.group(1).splitlines() if line.strip()]
    assert entries == ["contents: read"]
    build = _job_section(t, "build")
    assert not re.search(r"(?m)^\s+[A-Za-z0-9-]+:\s*write\b", build), "build job has a write permission"


def test_release_workflow_attestation_permissions_only_in_release_job():
    t = _release_workflow_text()
    release = _job_section(t, "release")
    assert t.count("id-token: write") == 1
    assert t.count("attestations: write") == 1
    assert "id-token: write" in release
    assert "attestations: write" in release
    assert "id-token" not in _job_section(t, "build")
    assert "attestations" not in _job_section(t, "build")


def test_release_job_only_tags_needs_build_and_installs_nothing():
    t = _release_workflow_text()
    release = _job_section(t, "release")
    assert re.search(r"(?m)^    if:\s*startsWith\(github\.ref, 'refs/tags/v'\)\s*$", release)
    assert re.search(r"(?m)^    needs:\s*build\s*$", release)
    low = release.lower()
    for forbidden in ("pip", "npm", "setup-python"):
        assert forbidden not in low, f"release job mentions {forbidden}"


def test_release_workflow_attests_before_verifying_before_draft_release():
    release = _job_section(_release_workflow_text(), "release")
    attest = release.find("actions/attest@")
    verify = release.find("gh attestation verify")
    publish = release.find("gh release create")
    assert attest != -1 and verify != -1 and publish != -1
    assert attest < verify < publish


def test_code_signing_policy_documents_attestation():
    t = (ROOT / "CODE_SIGNING_POLICY.md").read_text(encoding="utf-8")
    assert "gh attestation verify" in t
    low = t.lower()
    assert "windows builds are unsigned" not in low
    assert "the program is free of bugs" in low
    assert "build records start with v0.8.1" in low


# --- signing: GitHub builds, the maintainer signs, GitHub checks and packs ---------------

def _finish_workflow_text():
    path = ROOT / ".github" / "workflows" / "finish-signed-release.yml"
    return path.read_text(encoding="utf-8")


def _sign_script_text():
    return (ROOT / "scripts" / "sign-release.ps1").read_text(encoding="utf-8")


def test_finish_workflow_pins_every_action_to_a_full_commit_id():
    refs = re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@(\S+)", _finish_workflow_text())
    assert refs, "no uses: lines found"
    for action, ref in refs:
        assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{action}@{ref} is not a full commit id"


def test_finish_workflow_runs_by_hand_on_tags_and_installs_nothing():
    t = _finish_workflow_text()
    assert re.search(r"(?m)^on:\n  workflow_dispatch:\s*$", t)
    assert re.search(r"(?m)^    if:\s*startsWith\(github\.ref, 'refs/tags/v'\)\s*$", t)
    assert re.search(r"(?m)^permissions:\n  contents: read\s*$", t)
    for forbidden in ("pip install", "npm", "choco", "winget", "setup-python"):
        assert forbidden not in t.lower(), forbidden


def test_finish_workflow_checks_everything_before_it_records_and_uploads():
    t = _finish_workflow_text()
    steps = ["isDraft", "release.yml", "build-installer.yml", "check-signed.ps1",
             "Compress-Archive", "actions/attest@", "gh release upload"]
    places = [t.find(step) for step in steps]
    assert -1 not in places
    assert places == sorted(places)


def test_signing_never_publishes_a_release():
    for t in (_finish_workflow_text(), _installer_workflow_text(), _sign_script_text()):
        assert "release edit" not in t
        assert "--draft=false" not in t


def test_sign_script_verifies_the_build_before_it_signs():
    t = _sign_script_text()
    get, add = t.index("function Get-BuiltFile"), t.index("function Add-SignedFile")
    assert get < t.index("attestation verify") < add < t.index("$signtool sign") < t.index("release upload")
    steps = ["Get-BuiltFile 'CodaAssistive-unsigned.exe'", "Get-BuiltFile 'Uninstall-unsigned.exe'",
             "Read-Host", "Add-SignedFile 'CodaAssistive'", "Add-SignedFile 'Uninstall'",
             "workflow run build-installer.yml", "Get-BuiltFile 'CodaAssistive-setup-unsigned.exe'",
             "Add-SignedFile 'CodaAssistive-setup'", "workflow run finish-signed-release.yml"]
    places = [t.find(step) for step in steps]
    assert -1 not in places
    assert places == sorted(places)
    assert "/fd SHA256" in t and "/tr http" in t and "/td SHA256" in t


def test_both_signing_steps_expect_the_same_certificate():
    pattern = r"\b[0-9A-F]{40}\b"
    assert len(set(re.findall(pattern, _sign_script_text()))) == 1
    assert re.findall(pattern, _sign_script_text()) == re.findall(pattern, _check_script_text())


# --- Windows installer -------------------------------------------------------------------

def _installer_workflow_text():
    return (ROOT / ".github" / "workflows" / "build-installer.yml").read_text(encoding="utf-8")


def _check_script_text():
    return (ROOT / "scripts" / "check-signed.ps1").read_text(encoding="utf-8")


def _installer_script_text():
    return (ROOT / "packaging" / "coda-assistive.iss").read_text(encoding="utf-8")


def test_installer_workflow_pins_every_action_to_a_full_commit_id():
    refs = re.findall(r"uses:\s*([\w.-]+/[\w.-]+)@(\S+)", _installer_workflow_text())
    assert refs, "no uses: lines found"
    for action, ref in refs:
        assert re.fullmatch(r"[0-9a-f]{40}", ref), f"{action}@{ref} is not a full commit id"


def test_installer_workflow_runs_by_hand_on_tags_and_installs_nothing():
    t = _installer_workflow_text()
    assert re.search(r"(?m)^on:\n  workflow_dispatch:\s*$", t)
    assert re.search(r"(?m)^    if:\s*startsWith\(github\.ref, 'refs/tags/v'\)\s*$", t)
    assert re.search(r"(?m)^permissions:\n  contents: read\s*$", t)
    for forbidden in ("pip install", "npm", "choco", "winget", "setup-python"):
        assert forbidden not in t.lower(), forbidden


def test_installer_workflow_checks_both_files_before_it_builds():
    t = _installer_workflow_text()
    steps = ["isDraft", "release.yml", "check-signed.ps1", "build-installer.ps1",
             "actions/attest@", "gh release upload"]
    places = [t.find(step) for step in steps]
    assert -1 not in places
    assert places == sorted(places)


def test_signature_check_covers_signer_timestamp_and_contents():
    t = _check_script_text()
    for part in ("Get-AuthenticodeSignature", "'Valid'", "Thumbprint -ne $thumbprint",
                 "TimeStamperCertificate", "check_signed_exe.py"):
        assert part in t, part


def test_installer_is_per_user_and_signs_its_uninstaller():
    t = _installer_script_text()
    assert "PrivilegesRequired=lowest" in t
    assert "SignedUninstaller=yes" in t
    assert "MB_DEFBUTTON2, IDNO" in t   # keeping settings is the default, also when silent


def test_installer_and_program_use_the_same_running_mutex():
    entry = (ROOT / "packaging" / "coda_assistive_entry.py").read_text(encoding="utf-8")
    name = re.search(r"(?m)^AppMutex=(\w+)$", _installer_script_text()).group(1)
    assert f'CreateMutexW(None, False, "{name}")' in entry


def test_uninstaller_removes_exactly_the_models_coda_offers():
    from coda_assistive.config import MODELS
    assert re.findall(r"RemoveSpeechModel\('([^']+)'\);", _installer_script_text()) == MODELS


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_running_program_holds_the_mutex():
    import ctypes
    import importlib.util
    path = ROOT / "packaging" / "coda_assistive_entry.py"
    spec = importlib.util.spec_from_file_location("coda_entry", path)
    entry = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(entry)
    entry._hold_running_mutex()
    handle = ctypes.windll.kernel32.OpenMutexW(0x00100000, False, "CodaAssistiveRunning")
    assert handle
    ctypes.windll.kernel32.CloseHandle(handle)
