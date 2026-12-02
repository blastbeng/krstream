"""Accounts, passwords and API keys: the two ways a client proves it may watch.

The service no longer trusts the network a call arrives from. Every client — a Kodi box on the LAN,
one behind a VPN, one on the internet — presents either an API key or a username and password, and
the account behind it must have been approved by an administrator.

Only derivations are stored: a PBKDF2-HMAC-SHA256 hash for the password, a SHA-256 digest for the
API key. Neither can be recovered from the SQLite file, and an API key is shown once, when it is
created, so losing it means rotating it. This module owns that arithmetic; the web layer owns the
pages and the API layer owns the headers.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta

from krstream.storage import Storage

PASSWORD_ALGORITHM = "pbkdf2_sha256"
PASSWORD_ITERATIONS = 260_000
PASSWORD_MIN_LENGTH = 4
PASSWORD_MAX_LENGTH = 1024
SESSION_COOKIE = "krstream_session"
API_KEY_HEADER = "X-Api-Key"
API_KEY_PREFIX = "krs_"
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,63}$")
ROLES = ("admin", "user")


class AuthError(RuntimeError):
    """A refusal with a reason the caller can turn into a sentence of its own."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    padding = "=" * (-len(text) % 4)
    return base64.urlsafe_b64decode(text + padding)


def hash_password(
    password: str, *, salt: bytes | None = None, iterations: int | None = None
) -> str:
    """A self-describing derivation, so a future work factor can verify old passwords too."""
    if not isinstance(password, str) or not password:
        raise AuthError("empty-password")
    rounds = PASSWORD_ITERATIONS if iterations is None else max(1, int(iterations))
    material = salt if salt is not None else secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), material, rounds)
    return f"{PASSWORD_ALGORITHM}${rounds}${_b64(material)}${_b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    """Constant-time verification of a stored derivation; a malformed one is simply false."""
    if not isinstance(password, str) or not isinstance(encoded, str):
        return False
    algorithm, _, rest = encoded.partition("$")
    rounds_text, _, rest = rest.partition("$")
    salt_text, _, digest_text = rest.partition("$")
    if algorithm != PASSWORD_ALGORITHM or not salt_text or not digest_text:
        return False
    try:
        rounds = int(rounds_text)
        salt = _unb64(salt_text)
        expected = _unb64(digest_text)
    except (ValueError, TypeError):
        return False
    if rounds < 1 or rounds > 10_000_000:
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(actual, expected)


def hash_api_key(key: str) -> str:
    return hashlib.sha256((key or "").strip().encode("utf-8")).hexdigest()


def new_api_key() -> str:
    """A key the user copies once: enough entropy that the digest alone is safe to index."""
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def key_prefix(key: str) -> str:
    """The few characters shown on the dashboard so a user can tell two keys apart."""
    return key[: len(API_KEY_PREFIX) + 4]


def _now() -> datetime:
    return datetime.now(UTC)


def _check_username(username: str) -> str:
    value = (username or "").strip()
    if not USERNAME_PATTERN.match(value):
        raise AuthError("invalid-username")
    return value


def _check_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < PASSWORD_MIN_LENGTH:
        raise AuthError("weak-password")
    if len(password) > PASSWORD_MAX_LENGTH:
        raise AuthError("long-password")
    return password


def _public(user: dict | None) -> dict | None:
    """The user as templates and dependencies read it: never a hash."""
    if user is None:
        return None
    return {
        key: user.get(key)
        for key in (
            "id",
            "username",
            "role",
            "approved",
            "enabled",
            "wants_api_key",
            "api_key_prefix",
            "api_key_created_at",
            "api_key_last_used_at",
            "created_at",
            "approved_at",
            "last_login_at",
        )
    }


class AuthService:
    """One account store, one session store, and the rules that connect them."""

    def __init__(self, storage: Storage, *, session_hours: int = 24 * 7) -> None:
        self.storage = storage
        self.session_hours = max(1, int(session_hours))

    # -- the first administrator -------------------------------------------

    def ensure_admin(self, username: str, password: str) -> bool:
        """Create the bootstrap administrator, once. Never rewrites an existing password.

        The operator names it in the environment; a box that already has an administrator keeps
        it, so restarting with different variables cannot silently replace credentials.
        """
        if self.storage.count_admins() > 0:
            return False
        existing = self.storage.user_by_name(username)
        if existing is not None:
            self.storage.set_role(int(existing["id"]), "admin")
            self.storage.set_approved(int(existing["id"]), True)
            self.storage.set_enabled(int(existing["id"]), True)
            return True
        try:
            self.storage.create_user(
                _check_username(username),
                hash_password(_check_password(password)),
                role="admin",
                approved=True,
            )
        except AuthError:
            # A bootstrap credential the operator misconfigured must stop the boot, not be
            # replaced by a weaker default.
            raise
        return True

    # -- registration -------------------------------------------------------

    def register(
        self,
        username: str,
        password: str,
        *,
        wants_api_key: bool = False,
    ) -> dict:
        """A new account, waiting for approval. The first administrator is auto-approved."""
        name = _check_username(username)
        secret = _check_password(password)
        if self.storage.user_by_name(name) is not None:
            raise AuthError("username-taken")
        user_id = self.storage.create_user(
            name,
            hash_password(secret),
            role="user",
            approved=False,
            wants_api_key=bool(wants_api_key),
        )
        return _public(self.storage.user_by_id(user_id)) or {}

    # -- proving an account -------------------------------------------------

    def password_user(self, username: str, password: str) -> dict:
        user = self.storage.user_by_name(username or "")
        if user is None or not verify_password(
            password or "", str(user.get("password_hash") or "")
        ):
            raise AuthError("invalid-credentials")
        if not int(user.get("approved") or 0):
            raise AuthError("awaiting-approval")
        if not int(user.get("enabled") or 0):
            raise AuthError("disabled")
        self.storage.touch_login(int(user["id"]))
        return _public(user) or {}

    def api_key_user(self, key: str) -> dict:
        if not key or not key.strip():
            raise AuthError("invalid-credentials")
        user = self.storage.user_by_api_key(hash_api_key(key))
        if user is None:
            raise AuthError("invalid-credentials")
        if not int(user.get("approved") or 0):
            raise AuthError("awaiting-approval")
        if not int(user.get("enabled") or 0):
            raise AuthError("disabled")
        self.storage.touch_api_key(int(user["id"]))
        return _public(user) or {}

    # -- browser sessions ---------------------------------------------------

    def open_session(self, user_id: int) -> tuple[str, datetime]:
        raw = secrets.token_urlsafe(32)
        now = _now()
        expires = now + timedelta(hours=self.session_hours)
        self.storage.purge_sessions()
        self.storage.create_session(
            hash_api_key(raw), int(user_id), created_at=now, expires_at=expires
        )
        return raw, expires

    def session_user(self, raw: str) -> dict | None:
        if not raw:
            return None
        return _public(self.storage.session_user(hash_api_key(raw)))

    def close_session(self, raw: str) -> None:
        if raw:
            self.storage.delete_session(hash_api_key(raw))

    # -- API keys -----------------------------------------------------------

    def create_api_key(self, user_id: int) -> str:
        user = self.storage.user_by_id(int(user_id))
        if user is None:
            raise AuthError("unknown-user")
        if not int(user.get("approved") or 0) or not int(user.get("enabled") or 0):
            raise AuthError("awaiting-approval")
        key = new_api_key()
        self.storage.set_api_key(int(user_id), hash_api_key(key), key_prefix(key))
        return key

    def revoke_api_key(self, user_id: int) -> None:
        self.storage.clear_api_key(int(user_id))

    # -- changing a password ------------------------------------------------

    def change_password(self, user_id: int, current: str, new: str) -> dict:
        user = self.storage.user_by_id(int(user_id))
        if user is None:
            raise AuthError("unknown-user")
        if not verify_password(current or "", str(user.get("password_hash") or "")):
            raise AuthError("invalid-credentials")
        password = _check_password(new)
        self.storage.set_password(int(user_id), hash_password(password))
        self.storage.delete_user_sessions(int(user_id))
        return _public(self.storage.user_by_id(int(user_id))) or {}

    # -- administration -----------------------------------------------------

    def list_users(self) -> list[dict]:
        return [_public(row) or {} for row in self.storage.list_users()]

    def approve(self, user_id: int) -> None:
        self.storage.set_approved(int(user_id), True)

    def revoke_approval(self, user_id: int) -> None:
        self.storage.set_approved(int(user_id), False)
        self.storage.delete_user_sessions(int(user_id))

    def set_enabled(self, user_id: int, enabled: bool) -> None:
        self.storage.set_enabled(int(user_id), enabled)
        if not enabled:
            self.storage.delete_user_sessions(int(user_id))

    def set_role(self, user_id: int, role: str) -> None:
        if role not in ROLES:
            raise AuthError("invalid-role")
        if role != "admin":
            user = self.storage.user_by_id(int(user_id))
            if (
                user is not None
                and user.get("role") == "admin"
                and self.storage.count_admins() <= 1
            ):
                raise AuthError("last-admin")
        self.storage.set_role(int(user_id), role)

    def delete_user(self, user_id: int) -> None:
        user = self.storage.user_by_id(int(user_id))
        if user is None:
            return
        if user.get("role") == "admin" and self.storage.count_admins() <= 1:
            raise AuthError("last-admin")
        self.storage.delete_user(int(user_id))

    def user(self, user_id: int) -> dict | None:
        return _public(self.storage.user_by_id(int(user_id)))
