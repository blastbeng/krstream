"""Where a lane's client credential comes from at runtime — never from this repository.

The repository is public, so no client identifier, secret or token is written into it. A lane that
needs one asks this module, which walks the order the contract fixes. An **account credential** —
a subscription or login the operator owns — starts from the host's own secret, then stored data. A
**public client constant**, such as the identifier a provider's own web client signs with, has no
operator path at all (§13.2b.4): it is read from the provider's live public client and proved with
a real request, never from the environment or the secrets directory. Either way the proved value is
cached in SQLite with a TTL and its provenance, and a lane with no credential reports itself
degraded with the reason instead of falling back to a value compiled into this file.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

DEFAULT_TTL = timedelta(hours=12)

# What a host secret is called: the source and the credential name, uppercase, joined by an
# underscore. ``viki`` + ``app_id`` becomes ``VIKI_APP_ID`` in the environment, and the same name
# lowercase in the secrets directory.
ENV_TEMPLATE = "{source}_{name}"
FILE_TEMPLATE = "{source}_{name}"


class CredentialError(RuntimeError):
    """A credential was offered and the provider refused it; the lane must say so, not retry blind."""


@dataclass(frozen=True, slots=True)
class Credential:
    source: str
    name: str
    value: str
    provenance: str
    verified_at: datetime | None = None
    expires_at: datetime | None = None

    def expired(self, *, now: datetime | None = None) -> bool:
        if self.expires_at is None:
            return False
        return self.expires_at <= (now or datetime.now(UTC))


# One real request with the candidate value; True only when the provider answered as it promises.
Verifier = Callable[[str], bool]
# Candidate values read from the provider's own public client: no value is trusted until proved.
Discover = Callable[[], Iterable[str]]


class CredentialProvider:
    """Resolves ``(source, name)`` to a proved value, or to nothing with a reason to report."""

    def __init__(
        self,
        storage=None,
        *,
        env: Mapping[str, str] | None = None,
        secrets_dir: str | Path | None = None,
        ttl: timedelta = DEFAULT_TTL,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.storage = storage
        self.env = env
        self.secrets_dir = Path(secrets_dir) if secrets_dir else None
        self.ttl = ttl
        self._clock = clock or (lambda: datetime.now(UTC))
        self._memory: dict[tuple[str, str], Credential] = {}
        # The last reason a resolution produced nothing, so health can say why, not just "degraded".
        self.last_error: dict[tuple[str, str], str] = {}

    # -- the ordered chain --------------------------------------------------

    def get(
        self,
        source: str,
        name: str,
        *,
        verify: Verifier | None = None,
        discover: Discover | None = None,
        host_secret: bool = True,
    ) -> Credential | None:
        """Resolve one credential, proving it before anyone signs a request with it.

        ``host_secret=False`` is for a provider's *public client constants*: those have no
        operator path at all (§13.2b.4), so the host environment and the secrets directory are not
        consulted even when they happen to carry a matching name. Account credentials — a
        subscription or login the operator owns — keep the host secret as their first source.
        """
        key = (source, name)
        cached = self._memory.get(key)
        if cached is not None and not cached.expired(now=self._clock()):
            return cached
        self._memory.pop(key, None)

        if host_secret:
            host = self._host_secret(source, name)
            if host:
                credential = self._proved(source, name, host, "host", verify)
                if credential is not None:
                    return self._remember(credential)
                return None

        stored = self._stored(source, name)
        if stored is not None and not stored.expired(now=self._clock()):
            self._memory[key] = stored
            return stored

        if discover is None:
            self.last_error[key] = f"no host secret for {source}.{name} and nothing to discover"
            return None
        for candidate in discover():
            credential = self._proved(source, name, candidate, "public-client", verify)
            if credential is not None:
                return self._remember(credential)
        self.last_error.setdefault(
            key, f"no public client of {source} published a {name} the provider accepts"
        )
        return None

    def status(self, source: str, name: str) -> dict:
        """What health can report about one credential without leaking its value."""
        key = (source, name)
        credential = self._memory.get(key) or self._stored(source, name)
        if credential is None or credential.expired(now=self._clock()):
            return {
                "source": source,
                "name": name,
                "present": False,
                "provenance": None,
                "error": self.last_error.get(key) or f"no proved {source}.{name} is stored",
            }
        return {
            "source": source,
            "name": name,
            "present": True,
            "provenance": credential.provenance,
            "verified_at": credential.verified_at.isoformat() if credential.verified_at else None,
            "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
        }

    # -- the three sources --------------------------------------------------

    def _host_secret(self, source: str, name: str) -> str | None:
        variable = ENV_TEMPLATE.format(source=source, name=name).upper()
        if self.env is not None:
            value = (self.env.get(variable) or "").strip()
            if value:
                return value
        if self.secrets_dir is not None:
            path = self.secrets_dir / FILE_TEMPLATE.format(source=source, name=name).lower()
            try:
                value = path.read_text(encoding="utf-8").strip()
            except OSError:
                return None
            if value:
                return value
        return None

    def _stored(self, source: str, name: str) -> Credential | None:
        if self.storage is None:
            return None
        row = self.storage.credential(source, name)
        if row is None:
            return None
        return Credential(
            source=source,
            name=name,
            value=str(row["value"]),
            provenance=str(row["provenance"]),
            verified_at=row["verified_at"],
            expires_at=row["expires_at"],
        )

    def _proved(
        self,
        source: str,
        name: str,
        value: str,
        provenance: str,
        verify: Verifier | None,
    ) -> Credential | None:
        key = (source, name)
        if verify is not None:
            try:
                accepted = bool(verify(value))
            except Exception as error:  # noqa: BLE001 - a refused probe is a reportable answer
                self.last_error[key] = f"{type(error).__name__}: {error}"
                return None
            if not accepted:
                self.last_error[key] = (
                    f"the {provenance} {source}.{name} was refused by the provider"
                )
                return None
        moment = self._clock()
        credential = Credential(
            source=source,
            name=name,
            value=value,
            provenance=provenance,
            verified_at=moment,
            expires_at=moment + self.ttl,
        )
        self.last_error.pop(key, None)
        return credential

    def _remember(self, credential: Credential) -> Credential:
        self._memory[(credential.source, credential.name)] = credential
        if self.storage is not None:
            self.storage.save_credential(
                credential.source,
                credential.name,
                credential.value,
                provenance=credential.provenance,
                verified_at=credential.verified_at,
                expires_at=credential.expires_at,
            )
        return credential

    def forget(self, source: str, name: str) -> None:
        self._memory.pop((source, name), None)
        if self.storage is not None:
            self.storage.forget_credential(source, name)
