# Accounts and the web interface

Language: [English](accounts.md) · [한국어](../ko/accounts.md) · [Italiano](../it/accounts.md)

Every client authenticates. The credential that works everywhere is an **API key**: it is accepted
on the LAN, through a VPN and through the public HTTPS entry alike. A **username and password** is a
LAN/VPN-only credential — the backend refuses it when the request arrived through the public entry,
before it even looks at the secret, and the refusal names the API key as the internet credential.
The account behind either credential must have been approved by an administrator. There is no
shared API token in the backend environment.

## The web interface

Open `http://<host>:<port>/web` in a browser. It is deliberately small: a sign-in page, a
registration page, a dashboard that shows the values a Kodi box needs, and an administrator page
that approves people.

| Page | What it does |
| --- | --- |
| `/web/register` | Creates an account. It waits for approval before either credential works. |
| `/web/login` | Signs in with username and password and opens a browser session. |
| `/web/dashboard` | Shows the backend address, the username, the API-key state, and the button that creates or revokes a key. Also changes the password. |
| `/web/admin/users` | Administrators only: approve pending accounts, disable or enable accounts, delete them. |

The interface is a **LAN/VPN surface**. It answers on a LAN IP or a VPN address, and the sign-in
page prints the address it was opened on, so the value to paste into the add-on comes from the very
page you are looking at. It is **never served through the public HTTPS entry**: any `/web` request
that arrives through the proxy is answered `404`, with no form, no redirect and no cookie, because
the public surface does not confirm that an interface exists. That answer is decided by the backend
itself, from the request's provenance, so it does not depend on how the proxy is configured. A
device that gets no answer is not reaching the service at all —
[troubleshooting](troubleshooting.md#the-web-interface-does-not-open-from-another-device) walks
through the paths.

## Reaching the backend through a reverse proxy

An operator may publish the JSON API on one HTTPS name with a reverse proxy that only terminates
TLS and forwards the request unchanged to the backend's port. The proxy is not part of the security
boundary: both access rules are enforced in the backend.

- Tell the backend which peer is that proxy: `KRSTREAM_TRUSTED_PROXIES` (addresses or CIDRs).
  Forwarded headers from any other peer are ignored.
- Point the add-on at the full `https://` base URL and choose **API key**. A password typed on a
  box that reaches the service through that entry is refused — by design — and the add-on keeps the
  value you typed instead of blanking it.
- A proxied request that carries no forwarded client is treated as public, never as LAN.
- Every refusal the two rules make is recorded redacted: the log names the route and the reason,
  never a credential, and both refusals are counted in `/v1/health`.

## The first administrator

On its first boot the backend creates exactly one administrator from the on-host environment:

```sh
KRSTREAM_ADMIN_USERNAME=admin
KRSTREAM_ADMIN_PASSWORD=admin
```

`admin` / `admin` is the public default. Change it in the secrets file before the service is
reachable by anyone else. The bootstrap runs once: on later boots an existing administrator is left
untouched, so changing the variables does not silently replace a password. Change the password from
the dashboard instead.

Set `KRSTREAM_REGISTRATION_OPEN=false` once the household has its accounts, so nobody else can
register; accounts can still be created by the administrator.

## Two credentials, one account

### API key

Sign in, press **Create API key** on the dashboard, and copy the value. It is shown once — the
database holds only its SHA-256 digest, so it cannot be displayed again. A key can be revoked or
rotated from the same page without changing the password.

In the add-on choose **Authentication → Authentication method → API key** and paste the value. The
add-on sends it as `X-Api-Key` (and the backend also accepts `Authorization: Bearer <key>`).

### Username and password

In the add-on choose **Authentication method → Username and password**, then fill both fields. The
add-on sends them as HTTP Basic on every call.

Either method works for scraping or scripting:

```sh
curl -s -u '<user>:<password>' http://<host>:<port>/v1/stats
curl -s -H "X-Api-Key: <key>" http://<host>:<port>/v1/stats
```

Both proofs are checked against the same account state: a pending, disabled or deleted account is
refused even when the password or key is correct. Closing or disabling an account also closes its
browser sessions.

## Storage and safety

- Passwords are stored as PBKDF2-HMAC-SHA256 derivations with a per-account salt.
- API keys are stored as SHA-256 digests; the plaintext exists only in the answer that creates it.
- Browser sessions are HttpOnly, SameSite=Lax cookies; every state-changing form is a POST with a
  double-submit CSRF token.
- No credential is written to the repository, the docs, the logs or the project memory. Keep the
  bootstrap password in the on-host secrets file, never in this tree.
