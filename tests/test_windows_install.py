"""Run the project-only installer in native PowerShell without a harness or model."""

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "integrations/windows/install.ps1"
SKILL = ROOT / "skills/tierly"
FILES = {"SKILL.md", "references/config-and-routing.md", "scripts/route.py"}

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell installer")


def install(workspace, *args, script=SCRIPT):
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-File", str(script),
         "-Workspace", str(workspace), *args],
        capture_output=True, text=True, timeout=20,
    )


@pytest.mark.parametrize(("args", "layout"), [([], ".agents"), (["-Layout", "Claude"], ".claude")])
def test_install_copies_exact_files_and_never_overwrites(tmp_path, args, layout):
    project = tmp_path / "project [one]"
    project.mkdir()
    sibling = project / layout / "skills/another/SKILL.md"
    sibling.parent.mkdir(parents=True)
    sibling.write_bytes(b"unrelated")
    target = sibling.parent.parent / "tierly"
    result = install(project, *args)
    assert result.returncode == 0, result.stderr
    assert Path(result.stdout.strip()) == target
    assert {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()} == FILES
    for name in FILES:
        assert (target / name).read_bytes() == (SKILL / name).read_bytes()
    assert {p.relative_to(project).as_posix() for p in project.rglob("*") if p.is_file()} == {
        f"{layout}/skills/tierly/{name}" for name in FILES
    } | {f"{layout}/skills/another/SKILL.md"}

    (target / "SKILL.md").write_bytes(b"user changes")
    duplicate = install(project, *args)
    assert duplicate.returncode != 0 and "already exists" in duplicate.stderr
    assert (target / "SKILL.md").read_bytes() == b"user changes"
    assert sibling.read_bytes() == b"unrelated"


def test_incomplete_bundle_fails_before_creating_install_paths(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    script = tmp_path / "bundle/integrations/windows/install.ps1"
    script.parent.mkdir(parents=True)
    shutil.copyfile(SCRIPT, script)
    result = install(project, script=script)
    assert result.returncode != 0 and "Missing skill file" in result.stderr
    assert not list(project.iterdir())


def test_junction_cannot_redirect_install(tmp_path):
    project, outside = tmp_path / "project", tmp_path / "outside"
    project.mkdir()
    outside.mkdir()
    junction = project / ".agents"
    subprocess.run(["cmd.exe", "/d", "/c", "mklink", "/j", str(junction), str(outside)],
                   check=True, capture_output=True, timeout=10)
    result = install(project)
    assert result.returncode != 0 and "not a plain directory" in result.stderr
    assert not list(outside.iterdir())
