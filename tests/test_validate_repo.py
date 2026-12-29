"""Validate the public skill without relying on any local archive."""

import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from validate_repo import REQUIRED_FILES, SKILL, main, validate  # noqa: E402


@pytest.fixture()
def bundle(tmp_path: Path) -> Path:
    for rel in (*REQUIRED_FILES, SKILL):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, target)
    return tmp_path


def test_minimal_bundle_passes(bundle: Path) -> None:
    assert validate(ROOT) == []
    assert main(["--root", str(bundle)]) == 0


@pytest.mark.parametrize("rel", (*REQUIRED_FILES, SKILL))
def test_package_requires_each_file(bundle: Path, rel: Path) -> None:
    (bundle / rel).unlink()
    assert validate(bundle) == [f"{rel.as_posix()}: file not found"]
    assert main(["--root", str(bundle)]) == 1


@pytest.mark.parametrize(("text", "error"), [
    ("# Tierly\n", "must start with YAML frontmatter"),
    ("---\nname: tierly\n", "invalid or unterminated"),
    ("---\nname: [tierly\n---\nTask", "invalid or unterminated"),
    ("---\n- tierly\n---\nTask", "must be an object"),
    ("---\nname: other\ndescription: Test\n---\nTask", "name must"),
    ("---\nname: tierly\ndescription: true\n---\nTask", "description must be text"),
    ("---\nname: tierly\ndescription: Test\ntools: [shell]\n---\nTask", "only name and description"),
    ("---\nname: tierly\ndescription: Test\n---\n", "instructions are empty"),
])
def test_bad_skill_is_rejected(bundle: Path, text: str, error: str) -> None:
    (bundle / SKILL).write_text(text, encoding="utf-8")
    assert error in validate(bundle)[0]


def test_bad_encoding_is_rejected(bundle: Path) -> None:
    (bundle / SKILL).write_bytes(b"\xff")
    assert "cannot read UTF-8" in validate(bundle)[0]
