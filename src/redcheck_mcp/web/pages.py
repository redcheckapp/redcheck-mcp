"""The sign-in pages: plain server-rendered HTML, in English or Spanish. Every value is escaped."""

from __future__ import annotations

from html import escape

TEXT = {
    "en": {
        "sign_in_title": "Sign in to RedCheck",
        "wants": "{client} wants to connect to your RedCheck.",
        "identifier": "Email or username",
        "password": "Password",
        "sign_in": "Sign in",
        "or": "or",
        "consent_title": "Allow {client} to use your RedCheck?",
        "signed_in_as": "Signed in as {user}.",
        "can_do": "It will be able to read and change your tasks, subjects, routines, calendar and notes.",
        "demo": "Demo accounts get read-only access.",
        "back_to": "Then you'll go back to {host}.",
        "revoke": "You can revoke this access at any time from RedCheck.",
        "allow": "Allow",
        "deny": "Deny",
        "error_credentials": "Wrong email, username or password.",
        "error_unavailable": "RedCheck is unavailable right now. Try again in a moment.",
        "error_rate": "Too many failed attempts. Wait a few minutes and try again.",
        "expired_title": "This sign-in has expired",
        "expired": "This sign-in link has expired or is not valid. Start again from your app.",
        "done_title": "RedCheck is connected",
        "done": "RedCheck is connected to {client}. You can close this tab.",
    },
    "es": {
        "sign_in_title": "Inicia sesión en RedCheck",
        "wants": "{client} quiere conectarse a tu RedCheck.",
        "identifier": "Email o usuario",
        "password": "Contraseña",
        "sign_in": "Entrar",
        "or": "o",
        "consent_title": "¿Permitir que {client} use tu RedCheck?",
        "signed_in_as": "Has iniciado sesión como {user}.",
        "can_do": "Podrá ver y cambiar tus tareas, asignaturas, rutinas, calendario y notas.",
        "demo": "Las cuentas demo solo tienen acceso de lectura.",
        "back_to": "Después volverás a {host}.",
        "revoke": "Puedes revocar este acceso cuando quieras desde RedCheck.",
        "allow": "Permitir",
        "deny": "Denegar",
        "error_credentials": "Email, usuario o contraseña incorrectos.",
        "error_unavailable": "RedCheck no está disponible ahora mismo. Inténtalo de nuevo en un momento.",
        "error_rate": "Demasiados intentos fallidos. Espera unos minutos y vuelve a intentarlo.",
        "expired_title": "Este inicio de sesión ha caducado",
        "expired": "Este enlace de inicio de sesión ha caducado o no es válido. Empieza de nuevo desde tu app.",
        "done_title": "RedCheck está conectado",
        "done": "RedCheck ya está conectado a {client}. Puedes cerrar esta pestaña.",
    },
}

STYLE = """
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
font-family:system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:#f6f6f7;color:#18181b}
main{width:100%;max-width:380px;margin:24px;padding:32px;background:#fff;border:1px solid #e4e4e7;
border-radius:16px}
.brand{display:flex;align-items:center;gap:8px;font-weight:800;letter-spacing:.08em;font-size:14px;
margin-bottom:24px}
.brand span{width:12px;height:12px;border-radius:3px;background:#dc2626}
h1{font-size:20px;margin:0 0 8px}
p{margin:0 0 12px;color:#52525b;font-size:14px;line-height:1.5}
label{display:block;font-size:13px;font-weight:600;margin:16px 0 6px}
input{width:100%;padding:10px 12px;border:1px solid #d4d4d8;border-radius:10px;font-size:15px}
input:focus{outline:2px solid #dc2626;outline-offset:1px;border-color:#dc2626}
button{width:100%;margin-top:20px;padding:11px;border:0;border-radius:10px;font-size:15px;font-weight:600;
cursor:pointer;background:#dc2626;color:#fff}
button.secondary{background:#f4f4f5;color:#18181b;margin-top:10px}
.error{padding:10px 12px;border-radius:10px;background:#fef2f2;color:#b91c1c;font-size:14px;margin:12px 0}
.or{display:flex;align-items:center;gap:12px;color:#a1a1aa;font-size:13px;margin:20px 0}
.or:before,.or:after{content:"";flex:1;height:1px;background:#e4e4e7}
.google{display:flex;justify-content:center;min-height:44px}
"""


def language(accept_language: str | None) -> str:
    first = (accept_language or "").split(",")[0].strip().lower()
    return "es" if first.startswith("es") else "en"


def _page(lang: str, title: str, body: str, head: str = "") -> str:
    return (f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{escape(title)}</title><style>{STYLE}</style>{head}</head>'
            f'<body><main><div class="brand"><span></span>REDCHECK</div>{body}</main></body></html>')


def _error(message: str | None) -> str:
    return f'<div class="error" role="alert">{escape(message)}</div>' if message else ""


def login_page(lang: str, *, request_id: str, csrf: str, client_name: str, error: str | None = None,
               google_client_id: str | None = None, google_login_uri: str | None = None) -> str:
    t = TEXT[lang]
    google = ""
    head = ""
    if google_client_id and google_login_uri:
        head = '<script src="https://accounts.google.com/gsi/client" async></script>'
        google = (f'<div class="or">{escape(t["or"])}</div>'
                  f'<div id="g_id_onload" data-client_id="{escape(google_client_id)}" '
                  f'data-login_uri="{escape(google_login_uri)}" data-ux_mode="redirect" '
                  f'data-auto_prompt="false"></div>'
                  f'<div class="google"><div class="g_id_signin" data-type="standard" data-size="large" '
                  f'data-text="signin_with" data-locale="{lang}"></div></div>')
    body = (f'<h1>{escape(t["sign_in_title"])}</h1>'
            f'<p>{escape(t["wants"].format(client=client_name))}</p>'
            f'{_error(error and t[error])}'
            f'<form method="post" action="/login">'
            f'<input type="hidden" name="request" value="{escape(request_id)}">'
            f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
            f'<label for="identifier">{escape(t["identifier"])}</label>'
            f'<input id="identifier" name="identifier" autocomplete="username" required autofocus>'
            f'<label for="password">{escape(t["password"])}</label>'
            f'<input id="password" name="password" type="password" autocomplete="current-password" required>'
            f'<button type="submit">{escape(t["sign_in"])}</button>'
            f'</form>{google}')
    return _page(lang, t["sign_in_title"], body, head)


def consent_page(lang: str, *, request_id: str, csrf: str, client_name: str, username: str | None,
                 redirect_host: str) -> str:
    t = TEXT[lang]
    signed_in = f'<p>{escape(t["signed_in_as"].format(user=username))}</p>' if username else ""
    body = (f'<h1>{escape(t["consent_title"].format(client=client_name))}</h1>'
            f'{signed_in}'
            f'<p>{escape(t["can_do"])} {escape(t["demo"])}</p>'
            f'<p>{escape(t["back_to"].format(host=redirect_host))} {escape(t["revoke"])}</p>'
            f'<form method="post" action="/consent">'
            f'<input type="hidden" name="request" value="{escape(request_id)}">'
            f'<input type="hidden" name="csrf" value="{escape(csrf)}">'
            f'<button type="submit" name="decision" value="allow">{escape(t["allow"])}</button>'
            f'<button type="submit" name="decision" value="deny" class="secondary">{escape(t["deny"])}</button>'
            f'</form>')
    return _page(lang, t["consent_title"].format(client=client_name), body)


def done_page(lang: str, *, client_name: str) -> str:
    t = TEXT[lang]
    return _page(lang, t["done_title"],
                 f'<h1>{escape(t["done_title"])}</h1><p>{escape(t["done"].format(client=client_name))}</p>')


def expired_page(lang: str) -> str:
    t = TEXT[lang]
    return _page(lang, t["expired_title"], f'<h1>{escape(t["expired_title"])}</h1><p>{escape(t["expired"])}</p>')
