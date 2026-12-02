"""The small web interface: register, sign in, read the plugin configuration, approve people.

It is deliberately one file of string templates and stdlib form parsing — no template engine, no
JavaScript, no asset pipeline. Its whole job is the one thing the add-on cannot do for itself:
create and approve the accounts a Kodi box authenticates with, and show the values a user types
into the add-on settings.

Every state-changing form is a POST with a double-submit CSRF token and the session cookie is
HttpOnly + SameSite=Lax. Passwords never leave this process as anything but a PBKDF2 derivation.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Mapping

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from krstream import __version__
from krstream.auth import SESSION_COOKIE, AuthError, AuthService
from krstream.config import Settings

CSRF_COOKIE = "krstream_csrf"
CSRF_MAX_AGE = 24 * 3600

CSS = """
:root { color-scheme: light dark; --bg:#f6f7f9; --card:#fff; --ink:#16181d; --muted:#5b6472;
        --line:#dfe3e9; --accent:#1459c7; --ok:#0f7a43; --bad:#b42318; }
@media (prefers-color-scheme: dark) {
  :root { --bg:#12141a; --card:#1a1d25; --ink:#eef1f6; --muted:#a6afbd; --line:#2b303b;
          --accent:#7aa7ff; --ok:#57d394; --bad:#ff8f85; }
}
* { box-sizing: border-box; }
body { margin:0; background:var(--bg); color:var(--ink);
       font:15px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }
header { display:flex; gap:16px; align-items:center; padding:14px 20px;
         border-bottom:1px solid var(--line); background:var(--card); flex-wrap:wrap; }
header strong { font-size:17px; }
header nav { margin-left:auto; display:flex; gap:14px; align-items:center; flex-wrap:wrap; }
a { color:var(--accent); text-decoration:none; }
a:hover { text-decoration:underline; }
main { max-width:820px; margin:28px auto; padding:0 18px; }
.card { background:var(--card); border:1px solid var(--line); border-radius:12px;
        padding:20px; margin-bottom:18px; }
h1 { font-size:22px; margin:0 0 6px; }
h2 { font-size:16px; margin:0 0 12px; }
p.lead { color:var(--muted); margin:0 0 18px; }
label { display:block; font-weight:600; margin:12px 0 4px; }
input[type=text], input[type=password] { width:100%; padding:9px 11px; border-radius:8px;
        border:1px solid var(--line); background:var(--bg); color:var(--ink); }
button { margin-top:12px; padding:8px 14px; border-radius:8px; border:1px solid var(--accent);
         background:var(--accent); color:#fff; font-weight:600; cursor:pointer; }
button.ghost { background:transparent; color:var(--accent); }
button.danger { border-color:var(--bad); background:transparent; color:var(--bad); }
.row { display:flex; gap:8px; flex-wrap:wrap; align-items:center; }
.row form { margin:0; }
.muted { color:var(--muted); }
.ok { color:var(--ok); font-weight:600; }
.bad { color:var(--bad); font-weight:600; }
code, .code { font-family:ui-monospace,SFMono-Regular,Consolas,monospace; background:var(--bg);
              border:1px solid var(--line); border-radius:6px; padding:2px 6px; word-break:break-all; }
.key { display:block; margin:10px 0; padding:12px; font-size:14px; }
table { width:100%; border-collapse:collapse; font-size:14px; }
th, td { text-align:left; padding:8px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
th { color:var(--muted); font-weight:600; }
.tag { font-size:12px; border:1px solid var(--line); border-radius:999px; padding:1px 8px; }
.tag.ok { color:var(--ok); border-color:var(--ok); }
footer { text-align:center; color:var(--muted); font-size:12px; padding:24px; }
"""

MESSAGES = {
    "key-revoked": (
        "ok",
        "API key revoked. Clients using it must switch to a password or a new key.",
    ),
    "password-changed": ("ok", "Password changed. Sign in again with the new one."),
    "approved": ("ok", "Account approved."),
    "revoked": ("ok", "Approval withdrawn; the account can no longer sign in."),
    "enabled": ("ok", "Account enabled."),
    "disabled": ("ok", "Account disabled and its sessions closed."),
    "deleted": ("ok", "Account deleted."),
}


def _e(value: object) -> str:
    """Escape every interpolation: a username is data, never markup."""
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _cookies(response: Response, values: Mapping[str, str]) -> Response:
    for name, value in values.items():
        if value == "":
            response.delete_cookie(name)
            continue
        response.set_cookie(
            name,
            value,
            max_age=CSRF_MAX_AGE if name == CSRF_COOKIE else None,
            httponly=name == SESSION_COOKIE,
            samesite="lax",
        )
    return response


def _page(title: str, body: str, *, user: Mapping | None = None) -> str:
    if user is not None:
        links = (
            '<a href="/web/dashboard">Dashboard</a>'
            + ('<a href="/web/admin/users">Users</a>' if user.get("role") == "admin" else "")
            + f'<span class="muted">{_e(user.get("username"))}</span>'
            + '<form method="post" action="/web/logout" style="display:inline;margin:0">'
            '<button class="ghost" type="submit">Sign out</button></form>'
        )
    else:
        links = '<a href="/web/login">Sign in</a><a href="/web/register">Register</a>'
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{_e(title)} · krstream</title><style>{CSS}</style></head><body>"
        f"<header><strong>krstream</strong><nav>{links}</nav></header>"
        f"<main>{body}</main>"
        f"<footer>krstream {_e(__version__)} · one backend for your own Kodi boxes</footer>"
        "</body></html>"
    )


def _html(
    markup: str, *, status: int = 200, cookies: Mapping[str, str] | None = None
) -> HTMLResponse:
    response = HTMLResponse(markup, status_code=status)
    return _cookies(response, cookies or {})


def _redirect(location: str, cookies: Mapping[str, str] | None = None) -> RedirectResponse:
    response = RedirectResponse(location, status_code=303)
    return _cookies(response, cookies or {})


async def _form(request: Request) -> dict[str, str]:
    """Read an urlencoded form without adding a parser dependency."""
    raw = await request.body()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return {}
    fields: dict[str, str] = {}
    for pair in text.split("&"):
        if not pair:
            continue
        name, _, value = pair.partition("=")
        fields.setdefault(_unquote(name), _unquote(value))
    return fields


def _unquote(text: str) -> str:
    from urllib.parse import unquote_plus

    return unquote_plus(text)


def _csrf_token(request: Request) -> str:
    """One token per request: the hidden field and the cookie must carry the same value."""
    memo = getattr(request.state, "csrf_value", "")
    if memo:
        return memo
    cookie = request.cookies.get(CSRF_COOKIE, "") or secrets.token_urlsafe(24)
    request.state.csrf_value = cookie
    return cookie


def _csrf_field(request: Request) -> str:
    return f'<input type="hidden" name="csrf" value="{_e(_csrf_token(request))}">'


def _csrf_ok(request: Request, form: Mapping[str, str]) -> bool:
    expected = request.cookies.get(CSRF_COOKIE, "")
    presented = form.get("csrf", "")
    return bool(expected) and bool(presented) and hmac.compare_digest(expected, presented)


def _message(request: Request) -> str:
    code = request.query_params.get("ok", "")
    kind, text = MESSAGES.get(code, ("ok", ""))
    return f'<p class="{kind}">{_e(text)}</p>' if text else ""


def _first_header(request: Request, name: str) -> str:
    """The first value of a comma-separated header: a proxy chain lists the client-facing one first."""
    return (request.headers.get(name, "") or "").split(",")[0].strip()


def _forwarded(request: Request) -> tuple[str, str, str]:
    """Scheme, host and port as a reverse proxy reports them, empty where it says nothing.

    Both the de-facto ``X-Forwarded-*`` headers and the standard ``Forwarded`` one are read: a
    proxy on the host may speak either, and the only thing built from them is the address the web
    page tells the user to type, so a wrong or absent header falls back to the request itself.
    """
    scheme = _first_header(request, "x-forwarded-proto")
    host = _first_header(request, "x-forwarded-host")
    port = _first_header(request, "x-forwarded-port")
    if not (scheme or host or port):
        standard = _first_header(request, "forwarded")
        for part in standard.split(";"):
            key, _, value = part.partition("=")
            value = value.strip().strip('"')
            if not value:
                continue
            if key.strip().lower() == "proto" and not scheme:
                scheme = value
            elif key.strip().lower() == "host" and not host:
                host = value
    return scheme, host, port


def _base_url(request: Request, settings: Settings) -> str:
    """The address a Kodi box should type: configured if the operator pinned one, else this request.

    A LAN address, a VPN address and a reverse-proxied name all arrive as different ``Host``
    headers, so the request itself is the answer everywhere except behind a proxy that rewrites
    them; there the forwarded headers (or ``KRSTREAM_PUBLIC_URL``) carry the name the user typed.
    """
    if settings.public_url:
        return settings.public_url
    scheme, host, port = _forwarded(request)
    if host:
        parts = host.split(":", 1)[0]
        if port and ":" not in host:
            host = f"{parts}:{port}"
        return f"{scheme or request.url.scheme}://{host}".rstrip("/")
    return str(request.base_url).rstrip("/")


def _reached(request: Request, settings: Settings) -> str:
    """The address this page was opened on, named so it can be copied straight into Kodi."""
    return (
        '<p class="muted">This page is served at <span class="code">'
        f"{_e(_base_url(request, settings))}</span> — the address to type into the add-on when "
        "this is how you reached it.</p>"
    )


def _status(user: Mapping) -> str:
    if not int(user.get("approved") or 0):
        return '<span class="tag">awaiting approval</span>'
    if not int(user.get("enabled") or 0):
        return '<span class="tag">disabled</span>'
    return '<span class="tag ok">active</span>'


def build_web(auth: AuthService, settings: Settings) -> APIRouter:
    router = APIRouter()

    def _user(request: Request) -> dict | None:
        return auth.session_user(request.cookies.get(SESSION_COOKIE, ""))

    def _login_page(request: Request, error: str = "", *, status: int = 200) -> HTMLResponse:
        body = (
            '<div class="card"><h1>Sign in</h1>'
            '<p class="lead">The same account your Kodi add-on uses. Sign in to manage its '
            "credentials and to approve new accounts.</p>"
            + _reached(request, settings)
            + (f'<p class="bad">{_e(error)}</p>' if error else "")
            + f'<form method="post" action="/web/login">{_csrf_field(request)}'
            '<label for="username">Username</label>'
            '<input id="username" name="username" type="text" autocomplete="username" required>'
            '<label for="password">Password</label>'
            '<input id="password" name="password" type="password" autocomplete="current-password" '
            "required>"
            '<button type="submit">Sign in</button></form>'
            '<p class="muted">No account yet? <a href="/web/register">Register</a>.</p></div>'
        )
        return _html(
            _page("Sign in", body), status=status, cookies={CSRF_COOKIE: _csrf_token(request)}
        )

    def _dashboard(request: Request, user: dict, *, key: str = "", error: str = "") -> HTMLResponse:
        details = [
            ("Backend address", _base_url(request, settings)),
            ("Username", user["username"]),
            (
                "API key",
                f"{user.get('api_key_prefix')}… (active)"
                if user.get("api_key_prefix")
                else "none — create one below",
            ),
        ]
        rows = "".join(
            f'<tr><th>{_e(name)}</th><td><span class="code">{_e(value)}</span></td></tr>'
            for name, value in details
        )
        key_card = ""
        if key:
            key_card = (
                '<div class="card"><h2>Your new API key</h2>'
                '<p class="muted">Paste this into the add-on as the API key. It is shown only in '
                "this answer, so copy it now.</p>"
                f'<code class="key">{_e(key)}</code></div>'
            )
        key_form = (
            '<form method="post" action="/web/account/api-key">'
            + _csrf_field(request)
            + '<button type="submit">'
            + ("Rotate API key" if user.get("api_key_prefix") else "Create API key")
            + "</button></form>"
        )
        if user.get("api_key_prefix"):
            key_form += (
                '<form method="post" action="/web/account/api-key/revoke" style="margin-top:8px">'
                + _csrf_field(request)
                + '<button class="danger" type="submit">Revoke API key</button></form>'
            )
        body = (
            _message(request)
            + (f'<p class="bad">{_e(error)}</p>' if error else "")
            + key_card
            + '<div class="card"><h1>Connection</h1>'
            '<p class="lead">Settings → Add-ons → krstream → Configure.</p>'
            f"<table>{rows}</table>"
            '<p class="muted" style="margin-top:14px">Two ways to authenticate: the API key, or the '
            "username and password you signed in with. Configure either, or both — every Kodi box, "
            "whether on the LAN, a VPN or the internet, must present one of them.</p>"
            f'<div class="card" style="margin:16px 0 0"><h2>API key</h2>{key_form}</div>'
            "</div>"
            '<div class="card"><h2>Change password</h2>'
            '<form method="post" action="/web/account/password">'
            + _csrf_field(request)
            + '<label for="current">Current password</label>'
            '<input id="current" name="current" type="password" autocomplete="current-password" '
            "required>"
            '<label for="new">New password</label>'
            '<input id="new" name="new" type="password" autocomplete="new-password" required>'
            '<button type="submit">Change password</button></form></div>'
        )
        return _html(
            _page("Dashboard", body, user=user), cookies={CSRF_COOKIE: _csrf_token(request)}
        )

    def _admin_page(request: Request, user: dict) -> HTMLResponse:
        users = auth.list_users()
        pending = [row for row in users if not int(row.get("approved") or 0)]
        rows = []
        csrf = _csrf_field(request)
        for row in users:
            user_id = int(row["id"])
            actions = []
            if not int(row.get("approved") or 0):
                actions.append(
                    f'<form method="post" action="/web/admin/users/{user_id}/approve">'
                    f'{csrf}<button type="submit">Approve</button></form>'
                )
            else:
                if int(row.get("enabled") or 0):
                    actions.append(
                        f'<form method="post" action="/web/admin/users/{user_id}/disable">'
                        f'{csrf}<button class="danger" type="submit">Disable</button></form>'
                    )
                else:
                    actions.append(
                        f'<form method="post" action="/web/admin/users/{user_id}/enable">'
                        f'{csrf}<button type="submit">Enable</button></form>'
                    )
            if user_id != int(user["id"]):
                actions.append(
                    f'<form method="post" action="/web/admin/users/{user_id}/delete">'
                    f'{csrf}<button class="danger" type="submit">Delete</button></form>'
                )
            rows.append(
                "<tr>"
                f"<td><strong>{_e(row['username'])}</strong><br>"
                f'<span class="muted">{_e(row.get("created_at") or "")}</span></td>'
                f"<td>{_status(row)}</td><td>{_e(row.get('role'))}</td>"
                f"<td>{'yes' if row.get('api_key_prefix') else 'no'}</td>"
                f'<td><div class="row">{"".join(actions)}</div></td></tr>'
            )
        body = (
            _message(request) + '<div class="card"><h1>Users</h1>'
            f'<p class="lead">{len(users)} account(s), {len(pending)} waiting for approval.</p>'
            "<table><thead><tr><th>Account</th><th>State</th><th>Role</th><th>API key</th>"
            f"<th>Actions</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>"
            '<div class="card"><h2>How approval works</h2>'
            '<p class="muted">A new account can sign in to this website, but the add-on and the API '
            "refuse its credentials until an administrator approves it. Disabling closes the "
            "account's open sessions at once.</p></div>"
        )
        return _html(_page("Users", body, user=user), cookies={CSRF_COOKIE: _csrf_token(request)})

    def _require(request: Request) -> tuple[dict | None, Response | None]:
        user = _user(request)
        if user is None:
            return None, _redirect("/web/login")
        return user, None

    def _require_admin(request: Request) -> tuple[dict | None, Response | None]:
        user, response = _require(request)
        if user is None:
            return None, response
        if user.get("role") != "admin":
            return None, _html(
                _page(
                    "Forbidden",
                    '<div class="card"><h1>Not allowed</h1>'
                    "<p>This page is for administrators only.</p></div>",
                    user=user,
                ),
                status=403,
                cookies={CSRF_COOKIE: _csrf_token(request)},
            )
        return user, None

    def _register_error(request: Request, text: str) -> HTMLResponse:
        body = (
            '<div class="card"><h1>Register</h1>'
            f'<p class="bad">{_e(text)}</p>'
            '<p><a href="/web/register">Try again</a> or <a href="/web/login">sign in</a>.</p></div>'
        )
        return _html(
            _page("Register", body), status=400, cookies={CSRF_COOKIE: _csrf_token(request)}
        )

    @router.get("/web")
    def index(request: Request) -> Response:
        return _redirect("/web/dashboard" if _user(request) else "/web/login")

    @router.get("/web/login")
    def login_form(request: Request) -> Response:
        if _user(request) is not None:
            return _redirect("/web/dashboard")
        return _login_page(request)

    @router.post("/web/login")
    async def login(request: Request) -> Response:
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _login_page(request, "The form expired. Try again.", status=400)
        try:
            user = auth.password_user(form.get("username", ""), form.get("password", ""))
        except AuthError as error:
            text = {
                "awaiting-approval": "This account is waiting for an administrator's approval.",
                "disabled": "This account is disabled.",
            }.get(error.reason, "Wrong username or password.")
            status = 401 if error.reason == "invalid-credentials" else 403
            return _login_page(request, text, status=status)
        raw, _ = auth.open_session(int(user["id"]))
        return _redirect(
            "/web/dashboard",
            {SESSION_COOKIE: raw, CSRF_COOKIE: secrets.token_urlsafe(24)},
        )

    @router.post("/web/logout")
    async def logout(request: Request) -> Response:
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _redirect("/web/login")
        auth.close_session(request.cookies.get(SESSION_COOKIE, ""))
        return _redirect("/web/login", {SESSION_COOKIE: ""})

    @router.get("/web/register")
    def register_form(request: Request) -> Response:
        if not settings.registration_open:
            return _html(
                _page(
                    "Registration closed",
                    '<div class="card"><h1>Registration closed</h1>'
                    "<p>Ask the administrator to create an account for you.</p></div>",
                ),
                status=403,
            )
        body = (
            '<div class="card"><h1>Register</h1>'
            '<p class="lead">Create the account your Kodi box will authenticate with. An '
            "administrator approves it before it can watch.</p>"
            + _reached(request, settings)
            + f'<form method="post" action="/web/register">{_csrf_field(request)}'
            '<label for="username">Username</label>'
            '<input id="username" name="username" type="text" autocomplete="username" '
            'pattern="[A-Za-z0-9][A-Za-z0-9._-]{2,63}" required>'
            '<p class="muted">3–64 characters: letters, digits, dot, dash, underscore.</p>'
            '<label for="password">Password</label>'
            '<input id="password" name="password" type="password" autocomplete="new-password" '
            "required>"
            '<label for="password2">Repeat password</label>'
            '<input id="password2" name="password2" type="password" autocomplete="new-password" '
            "required>"
            '<label><input type="checkbox" name="wants_api_key" value="1"> '
            "I want an API key too (create it from the dashboard after approval)</label>"
            '<button type="submit">Create account</button></form></div>'
        )
        return _html(_page("Register", body), cookies={CSRF_COOKIE: _csrf_token(request)})

    @router.post("/web/register")
    async def register(request: Request) -> Response:
        form = await _form(request)
        if not settings.registration_open:
            return _html(_page("Registration closed", "<p>Registration is closed.</p>"), status=403)
        if not _csrf_ok(request, form):
            return _register_error(request, "The form expired. Try again.")
        if form.get("password", "") != form.get("password2", ""):
            return _register_error(request, "The two passwords differ.")
        try:
            auth.register(
                form.get("username", ""),
                form.get("password", ""),
                wants_api_key=form.get("wants_api_key") == "1",
            )
        except AuthError as error:
            return _register_error(
                request,
                {
                    "invalid-username": "Use 3–64 characters: letters, digits, dot, dash, underscore.",
                    "weak-password": "The password needs at least 4 characters.",
                    "username-taken": "That username is already taken.",
                }.get(error.reason, "The account could not be created."),
            )
        return _redirect("/web/register?done=1", {CSRF_COOKIE: secrets.token_urlsafe(24)})

    @router.get("/web/dashboard")
    def dashboard(request: Request) -> Response:
        if request.query_params.get("done") == "1":
            return _html(
                _page(
                    "Registered",
                    '<div class="card"><h1>Account created</h1>'
                    '<p class="ok">An administrator must approve it before the add-on can use '
                    "it.</p>"
                    '<p><a href="/web/login">Sign in</a> to see its state.</p></div>',
                )
            )
        user, response = _require(request)
        if user is None:
            return response
        return _dashboard(request, user)

    @router.post("/web/account/api-key")
    async def create_key(request: Request) -> Response:
        user, response = _require(request)
        if user is None:
            return response
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _redirect("/web/dashboard")
        try:
            key = auth.create_api_key(int(user["id"]))
        except AuthError:
            return _redirect("/web/dashboard")
        refreshed = auth.user(int(user["id"])) or user
        return _dashboard(request, refreshed, key=key)

    @router.post("/web/account/api-key/revoke")
    async def revoke_key(request: Request) -> Response:
        user, response = _require(request)
        if user is None:
            return response
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _redirect("/web/dashboard")
        auth.revoke_api_key(int(user["id"]))
        return _redirect("/web/dashboard?ok=key-revoked")

    @router.post("/web/account/password")
    async def change_password(request: Request) -> Response:
        user, response = _require(request)
        if user is None:
            return response
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _redirect("/web/dashboard")
        try:
            auth.change_password(int(user["id"]), form.get("current", ""), form.get("new", ""))
        except AuthError as error:
            text = (
                "The current password is wrong."
                if error.reason == "invalid-credentials"
                else "The new password needs at least 4 characters."
            )
            refreshed = auth.user(int(user["id"])) or user
            return _dashboard(request, refreshed, error=text)
        return _redirect("/web/login?ok=password-changed", {SESSION_COOKIE: ""})

    @router.get("/web/admin/users")
    def admin_users(request: Request) -> Response:
        user, response = _require_admin(request)
        if user is None:
            return response
        return _admin_page(request, user)

    async def _admin_action(request: Request, action, *, ok: str) -> Response:
        user, response = _require_admin(request)
        if user is None:
            return response
        form = await _form(request)
        if not _csrf_ok(request, form):
            return _redirect("/web/admin/users")
        try:
            user_id = int(request.path_params["user_id"])
        except (TypeError, ValueError):
            return _redirect("/web/admin/users")
        if user_id == int(user["id"]):
            return _redirect("/web/admin/users")
        try:
            action(user_id)
        except (AuthError, ValueError):
            return _redirect("/web/admin/users")
        return _redirect(f"/web/admin/users?ok={ok}")

    @router.post("/web/admin/users/{user_id}/approve")
    async def approve_user(request: Request) -> Response:
        return await _admin_action(request, auth.approve, ok="approved")

    @router.post("/web/admin/users/{user_id}/revoke")
    async def revoke_user(request: Request) -> Response:
        return await _admin_action(request, auth.revoke_approval, ok="revoked")

    @router.post("/web/admin/users/{user_id}/enable")
    async def enable_user(request: Request) -> Response:
        return await _admin_action(request, lambda uid: auth.set_enabled(uid, True), ok="enabled")

    @router.post("/web/admin/users/{user_id}/disable")
    async def disable_user(request: Request) -> Response:
        return await _admin_action(request, lambda uid: auth.set_enabled(uid, False), ok="disabled")

    @router.post("/web/admin/users/{user_id}/delete")
    async def delete_user(request: Request) -> Response:
        return await _admin_action(request, auth.delete_user, ok="deleted")

    return router
