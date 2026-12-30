"""Check T03. Usage: python check_t03.py <workdir> <fixture_dir>."""

import ast
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

from _inventory_check import report

HEADING = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$")
DEPENDENCY_CUE = re.compile(
    r"\b(?:use|uses|used|using|depend(?:s|ed|ing)?|dependenc(?:y|ies)|"
    r"import(?:s|ed|ing)?|re-?exports?|relies|from)\b",
    re.IGNORECASE,
)
NO_INTERNAL_DEPENDENCY = re.compile(
    r"\b(?:only\s+(?:the\s+)?(?:standard\s+library|stdlib)|no (?:internal|inventory|other) "
    r"(?:dependencies|modules|imports)|no dependencies|self-contained|"
    r"does not (?:use|depend on|import) (?:any )?(?:other |internal |inventory )?modules?)\b",
    re.IGNORECASE,
)
NEGATION = re.compile(r"\b(?:no|not|never|without)\b|\w+n['’]t\b", re.IGNORECASE)
DEPENDENCY_FIELD = re.compile(
    r"(?:^[ \t]*(?:[-*+][ \t]+)?|(?<=[.!?])[ \t]+)(?:direct[ \t]+)?"
    r"(?:(?:internal|inventory)[ \t]+)?(?:dependencies|depends[ \t]+on)[ \t]*:[ \t]*([^\n]+)",
    re.IGNORECASE | re.MULTILINE,
)
NONE_FIELD = re.compile(r"none(?:\s+(?:within|in)\s+`?inventory`?)?\.?", re.IGNORECASE)
CLAUSE_BREAK = re.compile(r"[.!?;]\s+|\n\s*\n")
# These fixture-specific concepts screen for filler, not semantic correctness.
ROLE_CONCEPTS = {
    "__init__": r"expos\w*|re-?export\w*|public (?:api|interface)|package(?:-level)? (?:api|facade|interface)",
    "models": (r"category|categories|stock record|domain (?:types|data)|data model|"
               r"(?:shared(?: inventory)?|inventory) (?:data )?types"),
    "store": r"sku|insertion order|index\w*|inventory collection",
    "pricing": r"discount\w*|tax\w*|round\w*|prices?",
    "pagination": r"slic\w*|page (?:sizes?|counts?|numbers?)|sequence\w*",
    "storage": r"snapshot\w*|serializ\w*|persist\w*|json",
    "report": r"format\w*|table\w*|total value|summary|summaries|summarize\w*",
    "cli": r"command\w*|terminal|argument\w*|prints?",
}


def public_functions(source: Path) -> set[str]:
    """Find public functions and methods declared in this source file."""
    tree = ast.parse(source.read_bytes())
    bodies = [tree.body]
    bodies.extend(
        node.body for node in tree.body
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_")
    )
    return {
        node.name
        for body in bodies
        for node in body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }


def internal_dependencies(source: Path, inventory: Path) -> set[str]:
    """Return sibling inventory modules imported by this module."""
    tree = ast.parse(source.read_bytes())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            if node.level >= 1:
                if node.module:
                    names.add(node.module.split(".", 1)[0])
                else:
                    names.update(alias.name.split(".", 1)[0] for alias in node.names)
            elif node.module and node.module.startswith("inventory."):
                names.add(node.module.split(".", 1)[1].split(".", 1)[0])
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith("inventory."):
                    names.add(alias.name.split(".", 1)[1].split(".", 1)[0])
    return {
        name for name in names
        if name != source.stem and (inventory / f"{name}.py").is_file()
    }


def parse_sections(text: str) -> list[dict[str, object]]:
    """Split markdown ATX headings into level, title, line, and section content."""
    lines = text.splitlines()
    headings: list[tuple[int, int, str]] = []
    in_fence = False
    for line_no, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING.match(line)
        if match:
            headings.append((line_no, len(match.group(1)), match.group(2).strip()))
    sections: list[dict[str, object]] = []
    for index, (line_no, level, title) in enumerate(headings):
        end = len(lines)
        for next_line, next_level, _ in headings[index + 1:]:
            if next_level <= level:
                end = next_line
                break
        sections.append({
            "line": line_no,
            "level": level,
            "title": title,
            "content": "\n".join(lines[line_no + 1:end]),
        })
    return sections


def title_matches_module(title: str, module: Path) -> bool:
    """Return whether a heading names this module by filename or stem."""
    for token in (module.name, module.stem):
        if re.search(rf"(?<![\w]){re.escape(token)}(?![\w])", title, re.IGNORECASE):
            return True
    return False


def has_role(section: str, module: Path) -> bool:
    """Require a fixture-specific role concept in prose, not an identifier list."""
    prose = re.sub(r"(?m)^\s{0,3}#{1,6}[ \t]+.*$|`[^`\n]*`", " ", section)
    concepts = ROLE_CONCEPTS.get(module.stem)
    return concepts is not None and bool(re.search(rf"\b(?:{concepts})\b", prose, re.IGNORECASE))


def check(workdir: Path, fixture: Path) -> str | None:
    """Validate the architecture document and compare all Python sources."""
    path = workdir / "docs" / "ARCHITECTURE.md"
    if not path.is_file():
        return "docs/ARCHITECTURE.md missing"
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return str(exc)

    original = {p.relative_to(fixture): p.read_bytes() for p in fixture.rglob("*.py")}
    current = {p.relative_to(workdir): p.read_bytes() for p in workdir.rglob("*.py")}
    changed = sorted(path for path in original.keys() | current.keys()
                     if original.get(path) != current.get(path))
    if changed:
        return f"Python file added, removed or changed: {changed[0].as_posix()}"

    inventory = fixture / "inventory"
    modules = sorted(inventory.rglob("*.py"))
    text = re.sub(r"<!--.*?-->|```.*?```|~~~.*?~~~", " ", text, flags=re.DOTALL)
    sections = parse_sections(text)
    module_matches: list[tuple[dict[str, object], list[Path]]] = []
    for section in sections:
        matched = [module for module in modules
                   if title_matches_module(str(section["title"]), module)]
        module_matches.append((section, matched))

    for module in modules:
        candidates = [
            section for section, matched in module_matches
            if matched == [module]
        ]
        if not candidates:
            return f"missing heading for {module.name}"
        section = min(candidates, key=lambda item: (int(item["level"]), int(item["line"])))
        content = str(section["content"])
        public = public_functions(module)
        deps = internal_dependencies(module, inventory)

        if not has_role(content, module):
            return f"{module.name} section needs a role description"
        for name in sorted(public):
            if not re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", content):
                return f"{module.name} section does not document public function: {name}"
        fields = DEPENDENCY_FIELD.findall(content.replace("**", ""))
        no_dependencies = NO_INTERNAL_DEPENDENCY.search(content) or any(NONE_FIELD.fullmatch(field.strip())
                                                                       for field in fields)
        if deps:
            clauses = CLAUSE_BREAK.split(content)
            # The label applies to each entry, but negation applies only to its own clause.
            clauses += [f"Dependencies: {part}" for field in fields for part in CLAUSE_BREAK.split(field)]
            if no_dependencies:
                return f"{module.name} section denies real internal dependencies"
            for dep in sorted(deps):
                # Import names are case-sensitive; a class like Store isn't the store module.
                mentions = [clause for clause in clauses if DEPENDENCY_CUE.search(clause)
                            and re.search(rf"\b{re.escape(dep)}\b", clause)]
                if not mentions or any(NEGATION.search(clause) for clause in mentions):
                    return f"{module.name} section must affirm its internal dependency: {dep}"
        elif not no_dependencies:
            return (f"{module.name} section must state that it has no internal "
                    "inventory dependencies or uses only the standard library")
    return None


if __name__ == "__main__":
    try:
        reason = check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
    except (OSError, UnicodeError, SyntaxError) as exc:
        reason = str(exc)
    sys.exit(report(reason))
