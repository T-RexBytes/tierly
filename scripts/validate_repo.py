#!/usr/bin/env python3
"""Validate the public Tierly skill package."""

from __future__ import annotations

import argparse
from pathlib import Path
from stat import S_ISLNK
from zipfile import BadZipFile, ZipFile
from zlib import error as ZipDataError

import yaml

SKILL_DIR = Path("skills/tierly")
SKILL = SKILL_DIR / "SKILL.md"
REQUIRED_FILES = (
    Path("LICENSE"),
    SKILL_DIR / "references/config-and-routing.md",
    SKILL_DIR / "scripts/route.py",
)


def check_skill(path: Path) -> str | None:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return "file not found"
    except (OSError, UnicodeError):
        return "cannot read UTF-8 skill file"
    if not lines or lines[0] != "---":
        return "must start with YAML frontmatter"
    try:
        end = lines.index("---", 1)
        fields = yaml.safe_load("\n".join(lines[1:end]))
    except (ValueError, yaml.YAMLError):
        return "invalid or unterminated YAML frontmatter"
    if not isinstance(fields, dict):
        return "frontmatter must be an object"
    if fields.get("name") != SKILL_DIR.name:
        return "name must be 'tierly'"
    description = fields.get("description")
    if not isinstance(description, str) or not description.strip() or len(description) > 1024:
        return "description must be text between 1 and 1024 characters"
    if set(fields) != {"name", "description"}:
        return "only name and description are allowed in frontmatter"
    if not any(line.strip() for line in lines[end + 1:]):
        return "skill instructions are empty"
    return None


def validate(root: Path) -> list[str]:
    errors = [f"{rel.as_posix()}: file not found" for rel in REQUIRED_FILES
              if not (root / rel).is_file()]
    error = check_skill(root / SKILL)
    if error:
        errors.append(f"{SKILL.as_posix()}: {error}")
    return errors


def archive_error(root: Path, archive: Path) -> str | None:
    files = {path.as_posix(): path for path in (*REQUIRED_FILES, SKILL)}
    directories = {parent.as_posix() + "/" for path in files.values()
                   for parent in path.parents if parent != Path(".")}
    try:
        with ZipFile(archive) as bundle:
            entries = bundle.infolist()
            names = {entry.filename for entry in entries}
            if (len(names) != len(entries) or not files.keys() <= names
                    or not names <= files.keys() | directories):
                return "archive must contain exactly the skill files and license, with no duplicates"
            for entry in entries:
                if S_ISLNK(entry.external_attr >> 16):
                    return f"archive contains a link: {entry.filename}"
                if not entry.is_dir():
                    expected = (root / files[entry.filename]).read_bytes()
                    if entry.file_size != len(expected) or bundle.read(entry) != expected:
                        return f"archive does not match source: {entry.filename}"
    except (OSError, BadZipFile, RuntimeError, ZipDataError):
        return "cannot read a valid skill ZIP"
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    parser.add_argument("--skill-archive", type=Path, help="also verify the release ZIP against the source tree")
    args = parser.parse_args(argv)
    errors = validate(args.root)
    if not errors and args.skill_archive and (error := archive_error(args.root, args.skill_archive)):
        errors.append(error)
    if errors:
        for error in errors:
            print(f"validate_repo: {error}")
        return 1
    print("validate_repo: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
