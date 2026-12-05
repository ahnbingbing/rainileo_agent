#!/usr/bin/env python3
"""Generate the P0 knowledge indexes so a fresh session can FIND existing code
instead of reinventing it (notes/knowledge_system_design.md, Phase 0).

Auto-generated (never hand-edit the outputs — re-run this):
  - notes/ENV_FLAGS.md       — every os.getenv/os.environ.get kill-switch: flag | default | modules
  - notes/AGENT_REGISTRY.md  — each agents/*.py: one-line purpose + public entry functions
  - scripts/CATALOG.md       — each reusable scripts/*.py (non `_` one-offs): purpose + usage

Why generated, not written: hand-maintained indexes drift the moment code changes and
become lies. This is cheap to re-run (pure static scan, no API) and should be regenerated
on a cadence / before relying on it.

    python3 scripts/gen_knowledge_index.py            # regenerate all three
    python3 scripts/gen_knowledge_index.py --check     # fail if out of date (CI/hook use)
"""
from __future__ import annotations
import ast
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "agents"
SCRIPTS = ROOT / "scripts"
NOTES = ROOT / "notes"

GETENV_RE = re.compile(
    r"""os\.(?:getenv|environ\.get)\(\s*["']([A-Z][A-Z0-9_]+)["']\s*(?:,\s*([^)]*?))?\s*\)"""
)


def _rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def _module_doc(path: Path) -> str:
    """Purpose line of a module docstring — skip a bare path/filename first line and
    strip a leading '<path> — ' / '<name>: ' prefix so the purpose isn't the filename."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return ""
    doc = ast.get_docstring(tree) or ""
    name = path.name
    stem = path.stem
    for raw in doc.splitlines():
        line = raw.strip()
        if not line:
            continue
        # strip a leading self-reference prefix: "agents/x.py — ...", "x.py: ...", "x — ..."
        line = re.sub(rf"^(?:\w[\w/]*/)?{re.escape(stem)}(?:\.py)?\s*[—:\-]\s*", "", line)
        # a line that is ONLY the path/name → not a purpose, keep scanning
        if line.rstrip("/.py") in (name, stem) or line in (name, stem, _rel(path)):
            continue
        # a divider line (===, ---, ***, ___) → skip
        if line and not re.search(r"[A-Za-z0-9가-힣]", line):
            continue
        if line:
            return line
    return ""


def _public_defs(path: Path, limit: int = 8) -> list[str]:
    """Top-level public def/class names (entry points), skipping private `_`."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.name.startswith("_"):
                out.append(node.name + ("()" if not isinstance(node, ast.ClassDef) else ""))
    return out[:limit]


def _usage_from_doc(path: Path) -> str:
    """Pull a one-line usage hint from the docstring (a line containing the script name
    or starting with python/bash)."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except Exception:
        return ""
    doc = ast.get_docstring(tree) or ""
    name = path.name
    for line in doc.splitlines():
        s = line.strip()
        if s.startswith(("python", "bash", "./")) and (name in s or "scripts/" in s):
            return s
    return ""


def _preceding_comment(lines: list[str], idx: int) -> str:
    """Nearest `# ...` comment block above line idx (0-based), skipping up to a few
    intervening code lines (the flag often sits under an `if`/assignment, with the
    explaining comment a couple lines up). So a flag is findable by the BEHAVIOUR its
    comment describes, not just its name."""
    j = idx - 1
    skips = 0
    # walk up to the nearest comment line, tolerating a little code/blank in between
    while j >= 0 and skips < 3:
        s = lines[j].strip()
        if s.startswith("#"):
            break
        if s and not s.startswith(('"""', "'''")):
            skips += 1
        j -= 1
    if j < 0 or not lines[j].strip().startswith("#"):
        return ""
    # collect the contiguous comment block
    out = []
    while j >= 0 and lines[j].strip().startswith("#") and len(out) < 4:
        out.append(lines[j].strip().lstrip("# ").strip())
        j -= 1
    return " ".join(reversed(out))


def gen_env_flags() -> str:
    """flag -> {default -> set(modules)} + a behaviour description from nearby comments."""
    flags: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
    desc: dict[str, str] = {}
    for base in (AGENTS, SCRIPTS):
        for py in sorted(base.rglob("*.py")):
            try:
                txt = py.read_text(encoding="utf-8")
            except Exception:
                continue
            flines = txt.splitlines()
            for m in GETENV_RE.finditer(txt):
                name = m.group(1)
                default = (m.group(2) or "").strip()
                default = re.sub(r"\s+", " ", default)[:40] or "—"
                flags[name][default].add(_rel(py))
                if not desc.get(name):
                    line_no = txt[:m.start()].count("\n")
                    c = _preceding_comment(flines, line_no)
                    if c:
                        desc[name] = re.sub(r"\s+", " ", c)[:160]
    lines = [
        "# ENV_FLAGS — all env-var kill-switches / knobs (AUTO-GENERATED, do not edit)",
        "",
        "> Regenerate: `python3 scripts/gen_knowledge_index.py`. Grep this before adding a NEW flag —",
        "> the behaviour you want may already have a switch. Default `—` = no default / computed.",
        "",
        f"**{len(flags)} distinct flags.**",
        "",
        "| flag | default(s) | what it does | used in |",
        "|------|-----------|--------------|---------|",
    ]
    for name in sorted(flags):
        defs = flags[name]
        default_str = " / ".join(sorted(f"`{d}`" for d in defs))
        mods = sorted({m for s in defs.values() for m in s})
        mod_str = ", ".join(mods[:3]) + (f" +{len(mods)-3}" if len(mods) > 3 else "")
        d = desc.get(name, "").replace("|", "\\|") or "—"
        lines.append(f"| `{name}` | {default_str} | {d} | {mod_str} |")
    return "\n".join(lines) + "\n"


def gen_agent_registry() -> str:
    lines = [
        "# AGENT_REGISTRY — what each agents/*.py module owns (AUTO-GENERATED, do not edit)",
        "",
        "> Regenerate: `python3 scripts/gen_knowledge_index.py`. Find which module does X before"
        " writing new code. Purpose = module docstring's first line; entries = public top-level defs.",
        "",
        "| module | purpose | key entry points |",
        "|--------|---------|------------------|",
    ]
    mods = sorted(p for p in AGENTS.glob("*.py") if p.name != "__init__.py")
    for py in mods:
        purpose = _module_doc(py).replace("|", "\\|")[:120] or "—"
        defs = ", ".join(f"`{d}`" for d in _public_defs(py)) or "—"
        lines.append(f"| `agents/{py.name}` | {purpose} | {defs} |")
    lines.insert(4, f"**{len(mods)} modules.**\n")
    return "\n".join(lines) + "\n"


def gen_scripts_catalog() -> str:
    reusable = sorted(p for p in SCRIPTS.glob("*.py")
                      if not p.name.startswith("_") and p.name != "gen_knowledge_index.py")
    oneoff = [p for p in SCRIPTS.glob("*.py") if p.name.startswith("_")]
    lines = [
        "# scripts/CATALOG — reusable pipeline scripts (AUTO-GENERATED, do not edit)",
        "",
        "> Regenerate: `python3 scripts/gen_knowledge_index.py`. **Check here before writing a new"
        " script** — the thing you need may already exist (e.g. `build_bumpers.py`). Excludes"
        f" {len(oneoff)} one-off `_*.py` diagnostics.",
        "",
        f"**{len(reusable)} reusable scripts.**",
        "",
        "| script | purpose | usage |",
        "|--------|---------|-------|",
    ]
    for py in reusable:
        purpose = _module_doc(py).replace("|", "\\|")[:110] or "—"
        usage = _usage_from_doc(py).replace("|", "\\|")[:80] or ""
        lines.append(f"| `scripts/{py.name}` | {purpose} | {usage} |")
    return "\n".join(lines) + "\n"


OUTPUTS = {
    NOTES / "ENV_FLAGS.md": gen_env_flags,
    NOTES / "AGENT_REGISTRY.md": gen_agent_registry,
    SCRIPTS / "CATALOG.md": gen_scripts_catalog,
}


def main() -> int:
    check = "--check" in sys.argv
    stale = []
    for path, fn in OUTPUTS.items():
        new = fn()
        old = path.read_text(encoding="utf-8") if path.exists() else ""
        if check:
            if new != old:
                stale.append(_rel(path))
        else:
            path.write_text(new, encoding="utf-8")
            print(f"wrote {_rel(path)} ({len(new.splitlines())} lines)")
    if check and stale:
        print("STALE (re-run gen_knowledge_index.py): " + ", ".join(stale))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
