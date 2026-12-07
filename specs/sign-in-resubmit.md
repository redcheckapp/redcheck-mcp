# Sign-in: resubmitted forms

## Context

The first real sign-in from Claude.ai worked, but the user ended on "This sign-in has expired". The log shows the consent form posted twice: the first `POST /consent` approved and redirected to Claude (code exchanged, tools listed), the second found the sign-in already consumed and returned the expired page (400).

A second submit happens with a double click, a reload, or the back button. Today it always shows the expired page, which reads as a failure when the connection worked. Worse, with a fast double click the browser drops the first response, so the redirect carrying the code is lost and the connection really fails.

## Requirements

### Remember finished sign-ins

- When a sign-in is approved or denied, the provider keeps a short record of it for `CODE_TTL` (10 minutes), in memory like pending sign-ins: its id, its CSRF token, the outcome, and the redirect URL it sent the browser to (with the code or the error).
- The record never holds the JWT, and is pruned like the rest.

### Resubmits

A `POST /consent`, or a `GET /consent?request=<id>`, for a finished sign-in:

- **Approved, code not yet exchanged:** redirect to the same URL again, same code. The browser lost the first redirect, so this completes the connection. It needs a matching CSRF token on POST.
- **Approved, code already exchanged:** a "done" page (200): "RedCheck is connected to {client}. You can close this tab." No redirect: the client already has its token, and a second callback with a used code would show an error there.
- **Denied:** redirect to the same error URL again.

Repeating `POST /login` or `POST /login/google` for a sign-in that already went past login sends the browser to `/consent?request=<id>`, which then applies the rules above, instead of signing in again.

An unknown or expired id still gets the expired page, as today. A POST with a CSRF token that doesn't match a finished sign-in also gets the expired page.

### Page

- `done_page(lang, client_name)` in `web/pages.py`, en/es, every value escaped, with the same security headers.
- The forms still need no JavaScript (the CSP allows only Google's script).

### Docs

- `CLAUDE.md` Auth section: one line on finished sign-ins and resubmits.

### Tests

- Double `POST /consent` with allow, before the code is exchanged: both answers redirect to the same URL with the same code, and exchanging it works once.
- `POST /consent` again after the code was exchanged: the done page, 200, with the client's name.
- `GET /consent?request=<id>` after approval behaves like the POST.
- Double deny: both redirect to the same error URL.
- `POST /login` again after login: redirect to `/consent?request=<id>`, and no second call to `/auth/login`.
- A resubmit with a wrong CSRF token: the expired page.
- A finished sign-in older than 10 minutes: the expired page.

## Acceptance criteria

| Id | Check | How |
|---|---|---|
| tests-pass | The whole test suite passes | `.venv/bin/python -m pytest` exits 0 |

## Out of scope

- Disabling buttons with JavaScript.
- Persisting pending or finished sign-ins across restarts.
