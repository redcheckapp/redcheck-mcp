"""Copy style (spec: specs/copy-purge.md).

Every string constant under src/redcheck_mcp/, docstrings included (tool
descriptions come from them), must have no long dash, angle quote or arrow,
and every page text must be short. Comments aren't strings, so they never
trip it.
"""

from __future__ import annotations

import ast
from pathlib import Path

from redcheck_mcp.web.pages import TEXT

SRC = Path(__file__).resolve().parent.parent / "src" / "redcheck_mcp"
MAX_PAGE_TEXT = 160

# Code points, so this file holds none of the characters it bans: em dash,
# en dash, the two angle quotes and the rightwards arrow.
BANNED = {chr(0x2014), chr(0x2013), chr(0xAB), chr(0xBB), chr(0x2192)}


def banned_strings(source: str) -> list[tuple[int, str]]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(char in node.value for char in BANNED):
                found.append((node.lineno, node.value))
    return found


def test_no_banned_characters_in_strings():
    issues = [
        f"{path.relative_to(SRC)}:{line} {text[:100]!r}"
        for path in sorted(SRC.rglob("*.py"))
        for line, text in banned_strings(path.read_text(encoding="utf-8"))
    ]
    assert not issues, "\n" + "\n".join(issues)


def test_page_texts_are_short():
    too_long = [
        f"{lang}.{key} ({len(text)})"
        for lang, texts in TEXT.items()
        for key, text in texts.items()
        if len(text) > MAX_PAGE_TEXT
    ]
    assert not too_long, too_long


def test_checker_catches_each_character():
    for char in BANNED:
        assert banned_strings(f"x = 'a {char} b'") == [(1, f"a {char} b")]
    assert banned_strings("# a comment " + chr(0x2014) + "\nx = 'fine'") == []
