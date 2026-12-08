# Copy purge: long texts, long dashes and «» quotes

## Context

Same purge as `redcheck-frontend/specs/copy-purge.md`, for the MCP server. People see its sign-in, consent and "done" pages (`web/pages.py`), and their AI assistant shows its tool names, descriptions and errors. The person wants short, plain copy everywhere: no long dashes (`—`, `–`), straight double quotes (`"`) instead of `«»`, no paragraph-length texts where a sentence does.

## Requirements

### Rules

Applies to every string in `src/redcheck_mcp/`: page texts (en and es), tool and parameter descriptions, resource and prompt texts, and error messages returned to agents.

1. **No long dashes.** No `—` or `–`. Rewrite with a comma, a colon, a period or parentheses. A range uses "to" / "a" or a plain hyphen.
2. **Straight double quotes.** `«` and `»` become `"`.
3. **No arrows in visible text.** No U+2192 arrow in page texts or messages: write paths and steps in words ("Open X and go to Y"). Internal shapes in descriptions that an agent needs literally (none known today) would be the only exception.
4. **Few colons.** Don't swap a long dash for a colon by reflex, and avoid "label: explanation" sentences in page texts and messages. Prefer a period, a comma or a semicolon. Formats an agent needs literally (`HH:MM`, `MONTHLY:<day>`) are not prose and stay.
5. **Short.**
   - Page texts (`web/pages.py`): titles a few words, other texts one or two short sentences, nothing over 160 characters.
   - Tool and parameter descriptions are instructions for an agent: keep every fact it needs (formats, time zone, which ids go together, what is permanent), but cut repetition and filler. No hard limit there.
6. Page texts keep en and es equivalent.

Not in scope: comments, `CLAUDE.md`, README, specs, test names.

### A check that keeps it this way

`tests/test_copy_style.py` walks every `.py` file under `src/redcheck_mcp/` with `ast` and fails, listing file, line and text, when any string constant (docstrings included, since tool descriptions come from them) contains `—`, `–`, `«`, `»` or a U+2192 arrow, or when a page text in `web/pages.py` (the values of its texts dict, both languages) is over 160 characters.

### Docs

- `CLAUDE.md`: one line under "How we work here" with the rules and the test's name.

## Acceptance criteria

| Id | Check | How |
|---|---|---|
| tests-pass | The whole suite passes, copy check included | `.venv/bin/python -m pytest` exits 0 |

## Out of scope

- The web app and the landing (their own specs).
- Tool behavior, names or parameters.
