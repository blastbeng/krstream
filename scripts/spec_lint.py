#!/usr/bin/env python3
"""Fail the build when the tree contradicts the project contract (§17).

The contract is enforced by code, not by memory: every rule below corresponds to a clause that
would otherwise be broken silently. The script reads tracked files only, never the network, and
prints one line per finding with the file and line it came from.

    python3 scripts/spec_lint.py

A deliberate exception carries the marker ``# spec-lint: allow`` on the line (or the line above),
the same way the secret gate carries ``# secret-check: allow``.
"""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check_no_secrets import tracked_files  # noqa: E402  (shared "what is in the tree" answer)

REPO_ROOT = Path(__file__).resolve().parent.parent

ALLOW_MARKER = "spec-lint: allow"

BACKEND = Path("backend/krstream")
ADDON = Path("addon/plugin.video.krstream")

# Our own endpoints and operator overrides. Anything else shaped like a per-source address is a
# violation of §9.2/§17: a source's address is runtime data, never configuration.
OWN_ENV = {
    "KRSTREAM_ADAPTERS",
    "KRSTREAM_ADMIN_PASSWORD",
    "KRSTREAM_ADMIN_USERNAME",
    "KRSTREAM_BREAKER_FAILURES",
    "KRSTREAM_BREAKER_RESET_SECONDS",
    "KRSTREAM_DB_PATH",
    "KRSTREAM_HOST",
    "KRSTREAM_HTTP_CACHE_SECONDS",
    "KRSTREAM_LOG_LEVEL",
    "KRSTREAM_MEDIA_PROXY_URL",
    "KRSTREAM_MEDIA_ROUTER",
    "KRSTREAM_MEDIA_TLS_VERIFY",
    "KRSTREAM_POLL_INTERVAL_MINUTES",
    "KRSTREAM_PORT",
    "KRSTREAM_PROXY_ATTEMPTS",
    "KRSTREAM_PROXY_BAN_FAILURES",
    "KRSTREAM_PROXY_BAN_MINUTES",
    "KRSTREAM_PROXY_BLACKLIST",
    "KRSTREAM_PROXY_BLACKLIST_MINUTES",
    "KRSTREAM_PROXY_COUNTRY_HINTS",
    "KRSTREAM_PROXY_DISCOVERY_INTERVAL_MINUTES",
    "KRSTREAM_PROXY_LIST_URLS",
    "KRSTREAM_PROXY_PARALLEL",
    "KRSTREAM_PROXY_POOL_MAX",
    "KRSTREAM_PROXY_PROBE_TIMEOUT_SECONDS",
    "KRSTREAM_PROXY_PROBE_URL",
    "KRSTREAM_PROXY_ROUTE_DEADLINE_SECONDS",
    "KRSTREAM_PROXY_VERIFY_BATCH",
    "KRSTREAM_PUBLIC_URL",
    "KRSTREAM_REGISTRATION_OPEN",
    "KRSTREAM_REQUEST_TIMEOUT_SECONDS",
    "KRSTREAM_RESOLVE_CACHE_SECONDS",
    "KRSTREAM_SECRETS_DIR",
    "KRSTREAM_SESSION_HOURS",
    "KRSTREAM_SOURCE_HOST_TTL_MINUTES",
    "KRSTREAM_USER_AGENT",
    "KRSTREAM_VPN_CATALOGUE_TIMEOUT_SECONDS",
    "KRSTREAM_VPN_CATALOGUE_URLS",
    "KRSTREAM_VPN_DIR",
    "KRSTREAM_VPN_DISCOVERY_MINUTES",
    "KRSTREAM_VPN_ENABLED",
    "KRSTREAM_VPN_INTERFACE",
    "KRSTREAM_VPN_MARK",
    "KRSTREAM_VPN_POOL_MAX",
    "KRSTREAM_VPN_VERIFY_BATCH",
    "KRSTREAM_VPN_VERIFY_TIMEOUT_SECONDS",
}

# Adapters whose platform has one canonical address of its own (an API lane and a platform service).
# A moving front belongs to the finder; these two are the source's own fixed service names, recorded
# in docs/*/configuration.md as the contract's documented amendment proposal for §9.2/§17.
CANONICAL_ADDRESS_ADAPTERS = {"viki", "kiwidisk"}
# Only the constant assignment itself is exempt (not any line that happens to mention it), so no
# other third-party address can hide behind the exception.
CANONICAL_ADDRESS_LINE = re.compile(r"^\s*(?:platform_url|web_client_url)\s*=\s*[\"']https?://")

PER_SOURCE_ENV = re.compile(r"\bKRSTREAM_[A-Z0-9]+_(?:BASE_URL|HOST|HOSTNAME|IP|DOMAIN|URL)\b")

# A scheme alone (``path.startswith(("http://", "https://"))``) is not an address; a host is.
URL_LITERAL = re.compile(r"https?://[A-Za-z0-9]")

CATEGORY_LIST = re.compile(r"^\s*(?:CATEGORIES|CATEGORY_LIST|CATEGORY_NAMES)\s*(?::[^=]+)?=")

# The contract allows the unified model to carry ``drm=None``; what it forbids is a branch that
# treats the two kinds of stream differently.
DRM_BRANCH = re.compile(
    r"\b(?:if|elif|while)\b[^\n]*\bdrm\b|\bdrm\b\s*(?:==|!=|\bis\b|\bnot\b)", re.IGNORECASE
)

# Listing, parsing, storage and routing: the places §10 forbids a DRM branch. The API serialises
# the block and the add-on applies it to the player, which is the one difference the contract
# allows, so neither is scanned here.
NO_DRM_BRANCH = (
    BACKEND / "adapters",
    BACKEND / "storage.py",
    BACKEND / "poller.py",
    BACKEND / "proxypool.py",
    BACKEND / "proxyrouter.py",
    BACKEND / "relay.py",
    BACKEND / "vpn.py",
    BACKEND / "discovery.py",
)

CAPTURED_SUFFIXES = (".html", ".htm", ".json", ".m3u", ".m3u8", ".mpd", ".har", ".dump")
CAPTURED_DIRS = {"fixtures", "fixture", "samples", "cassettes", "recordings"}

# §7.4, §8, §11: one Kodi artifact. Pages mirrors that Release asset under /repo for Kodi's zip
# installer; it never builds a zip of its own and never publishes a repository index.
SECOND_KODI_ARTIFACT = re.compile(r"plugin\.video\.krstream\.zip")

# §9.2b.4, §15.10: the tunnel lives in the container, and the container is never given the host's
# network, the host's PID namespace or privileged mode. The only capabilities it may ask for are the
# two a WireGuard/OpenVPN interface needs.
HOST_NETWORK = re.compile(r"(?mi)^\s*network_mode\s*:\s*[\"']?host\b")
HOST_PID = re.compile(r"(?mi)^\s*pid\s*:\s*[\"']?host\b")
PRIVILEGED = re.compile(r"(?mi)^\s*privileged\s*:\s*true\b")

# §1, §9.2b.5: a relay streams and forgets. Nothing in the backend may open a media file for
# writing, and no segment, manifest or recording may be named as a destination.
MEDIA_DESTINATION = re.compile(
    r"(?i)(?:open|write_bytes|write_text|copyfile|copy|move)\s*\([^\n)]*"
    r"\.(?:ts|m4s|mp4|mkv|m3u8|mpd|key)\b"
)

# §1, §9.2: the backend is a relay. A document that still says it never carries media contradicts
# the code it ships with (§2.5).
STALE_NO_RELAY = re.compile(
    r"(?i)(?:never|does not|doesn't|no)\s+(?:carry|carries|touch|touches|proxy|proxies|relay|relays)"
    r"[^.\n]{0,40}\b(?:media|byte|stream|segment)\b"
)

SESSION_RECORD_DIRS = {"notes", "diary", "drafts", "scratch"}
SESSION_RECORD_NAMES = {"todo.md", "tasks.md", "plan.md", "progress.md", "status.md", "notes.md"}
DATED_NAME = re.compile(r"^\d{4}-\d{2}-\d{2}\.md$")

# Kodi's own modules, plus the project itself. Everything else must be in Python's stdlib: the
# interpreter Kodi 21 ships decides what is available, and no external module may be imported.
KODI_MODULES = {"xbmc", "xbmcaddon", "xbmcgui", "xbmcplugin", "xbmcvfs", "krstream"}


def _stdlib_or_kodi(name: str) -> bool:
    return name in KODI_MODULES or name in sys.stdlib_module_names


TEXT_SUFFIXES = {
    ".py",
    ".md",
    ".yml",
    ".yaml",
    ".sh",
    ".xml",
    ".po",
    ".txt",
    ".example",
    ".toml",
    ".cfg",
}


class Lint:
    def __init__(self) -> None:
        self.problems: list[str] = []
        self.files = tracked_files()

    # -- helpers ---------------------------------------------------------

    def fail(self, path: str, line: int | None, message: str) -> None:
        where = f"{path}:{line}" if line else path
        self.problems.append(f"{where}: {message}")

    def read(self, relative: Path) -> str:
        try:
            return (REPO_ROOT / relative).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def allowed(self, lines: list[str], index: int) -> bool:
        """A finding is waived by the marker on its own line or the one above it."""
        window = lines[max(0, index - 1) : index + 1]
        return any(ALLOW_MARKER in line for line in window)

    def text_files(self):
        for path in self.files:
            if path.suffix.lower() in TEXT_SUFFIXES or path.name == ".env.example":
                yield path

    # -- §9.2, §17: no per-source address in configuration ---------------

    def per_source_env(self) -> None:
        for path in self.text_files():
            # A changelog entry is history: it records what the variable was called then, and
            # rewriting the past would be the drift, not the fix.
            if path.name.startswith("CHANGELOG"):
                continue
            lines = self.read(path).splitlines()
            for index, line in enumerate(lines):
                for name in PER_SOURCE_ENV.findall(line):
                    if name in OWN_ENV or self.allowed(lines, index):
                        continue
                    self.fail(
                        str(path),
                        index + 1,
                        f"{name} makes a source's address configuration (§9.2, §17)",
                    )

    def adapter_urls(self) -> None:
        for path in sorted((REPO_ROOT / BACKEND / "adapters").glob("*.py")):
            stem = path.stem
            relative = path.relative_to(REPO_ROOT)
            lines = self.read(relative).splitlines()
            for index, line in enumerate(lines):
                if not URL_LITERAL.search(line) or line.lstrip().startswith("#"):
                    continue
                # A platform with one canonical address also names its own public web client there,
                # which is where a lane reads its client identifier at runtime (§13). Neither is a
                # rotating front dressed up as configuration.
                if stem in CANONICAL_ADDRESS_ADAPTERS and CANONICAL_ADDRESS_LINE.match(line):
                    continue
                if self.allowed(lines, index):
                    continue
                self.fail(
                    str(relative),
                    index + 1,
                    "a third-party address in an adapter is configuration; the finder resolves it (§9.2)",
                )

    # -- §9.2: categories are what the source exposes live ----------------

    def hardcoded_categories(self) -> None:
        for path in self.text_files():
            if not (str(path).startswith(str(BACKEND)) or str(path).startswith(str(ADDON))):
                continue
            lines = self.read(path).splitlines()
            for index, line in enumerate(lines):
                if not CATEGORY_LIST.search(line) or self.allowed(lines, index):
                    continue
                self.fail(
                    str(path),
                    index + 1,
                    "a hardcoded category list; categories come from the source (§9.2, §11)",
                )

    def enabled_adapters_have_categories(self) -> None:
        """An enabled lane either reads the source's live navigation or declares its own lanes."""
        for path in sorted((REPO_ROOT / BACKEND / "adapters").glob("*.py")):
            text = self.read(path.relative_to(REPO_ROOT))
            if not re.search(r"^\s{4}enabled\s*=\s*True", text, re.MULTILINE):
                continue
            live = re.search(r"^\s{4}fetches_categories\s*=\s*True", text, re.MULTILINE)
            lanes = re.search(r"^\s{4}def lanes\(", text, re.MULTILINE)
            if not (live or lanes):
                self.fail(
                    str(path.relative_to(REPO_ROOT)),
                    None,
                    "enabled adapter has no category story: neither a live list nor its own lanes (§9.2)",
                )

    # -- §10, §17: one path for DRM and non-DRM --------------------------

    def drm_branches(self) -> None:
        for target in NO_DRM_BRANCH:
            root = REPO_ROOT / target
            paths = sorted(root.glob("*.py")) if root.is_dir() else [root]
            for path in paths:
                relative = path.relative_to(REPO_ROOT)
                lines = self.read(relative).splitlines()
                for index, line in enumerate(lines):
                    if DRM_BRANCH.search(line) and not self.allowed(lines, index):
                        self.fail(
                            str(relative),
                            index + 1,
                            "DRM named in listing/parsing/storage/routing; one path serves both (§10)",
                        )

    # -- §15, §17: captured responses never live in the tree -------------

    def captured_responses(self) -> None:
        for path in self.files:
            parts = {part.lower() for part in path.parts[:-1]}
            if parts & CAPTURED_DIRS:
                self.fail(str(path), None, "captured source data in the tree (§15, §17)")
                continue
            if path.suffix.lower() in CAPTURED_SUFFIXES:
                self.fail(
                    str(path),
                    None,
                    "a saved source response; knowledge goes to the project memory (§15, §22)",
                )

    # -- §2.3, §12, §17: session records are memory, never files ---------

    def session_records(self) -> None:
        for path in self.files:
            parts = {part.lower() for part in path.parts[:-1]}
            name = path.name.lower()
            if parts & SESSION_RECORD_DIRS:
                self.fail(
                    str(path), None, "a session record in the tree; it belongs in memory (§2.3)"
                )
            elif name in SESSION_RECORD_NAMES:
                self.fail(str(path), None, "a scratch/session document in the tree (§2.3, §17)")
            elif DATED_NAME.match(name):
                self.fail(str(path), None, "a dated session document in the tree (§2.3, §17)")

    # -- §7.6, §8, §17: one registry, two tags, the box on latest --------

    def image_policy(self) -> None:
        workflow = self.read(Path(".github/workflows/image.yml"))
        if not workflow:
            self.fail(".github/workflows/image.yml", None, "the image workflow is missing (§8)")
            return
        images = re.findall(r"^\s*IMAGE_NAME:\s*(\S+)", workflow, re.MULTILINE)
        if not images:
            self.fail(".github/workflows/image.yml", None, "no IMAGE_NAME (§8)")
        for image in images:
            if not image.startswith("ghcr.io/"):
                self.fail(
                    ".github/workflows/image.yml",
                    None,
                    f"{image} is not the registry the contract names (§8: ghcr.io)",
                )
        if "type=raw,value=latest" not in workflow:
            self.fail(
                ".github/workflows/image.yml", None, "the build no longer publishes :latest (§7.6)"
            )

        compose = self.read(Path("docker-compose.yml"))
        match = re.search(r"^\s*image:\s*(\S+)", compose, re.MULTILINE)
        if not match:
            self.fail("docker-compose.yml", None, "no image reference (§7.6)")
        else:
            default = match.group(1)
            default = default.split(":-")[-1].rstrip("}") if "${" in default else default
            if not default.endswith(":latest"):
                self.fail(
                    "docker-compose.yml",
                    None,
                    f"the stack must run :latest, not {default} (§6, §7.6)",
                )
            for image in images:
                if not default.startswith(image):
                    self.fail(
                        "docker-compose.yml",
                        None,
                        f"the stack pulls {default} but CI publishes {image} (§7.6, §8)",
                    )

    # -- §7.4, §8, §11, §17: one Kodi artifact, on the Release -----------

    def kodi_distribution(self) -> None:
        release = self.read(Path(".github/workflows/release.yml"))
        if "build_installer.py" not in release:
            self.fail(
                ".github/workflows/release.yml",
                None,
                "the Release does not build krstream-installer.zip (§8, §11)",
            )
        pages = self.read(Path(".github/workflows/pages.yml"))
        if "build_installer.py" in pages:
            self.fail(
                ".github/workflows/pages.yml",
                None,
                "Pages builds a zip of its own; it mirrors the Release asset (§7.4, §8, §17)",
            )
        if "publish_installer_dir.py" not in pages:
            self.fail(
                ".github/workflows/pages.yml",
                None,
                "the browsable /repo directory is not filled from the Release (§7.4, §8, §17)",
            )

        for path in self.text_files():
            if path.name.startswith("CHANGELOG"):
                continue  # a changelog records what shipped then; it is history, not instructions
            if path.parts[0] not in ("docs", ".github") and not path.name.startswith("README"):
                continue
            lines = self.read(path).splitlines()
            for index, line in enumerate(lines):
                if self.allowed(lines, index):
                    continue
                if SECOND_KODI_ARTIFACT.search(line):
                    self.fail(
                        str(path),
                        index + 1,
                        "a second Kodi artifact; the Release ships krstream-installer.zip only "
                        "(§11, §17)",
                    )

    # -- §11, §17: the add-on is stdlib only -----------------------------

    def addon_imports(self) -> None:
        for root in (REPO_ROOT / ADDON,):
            for path in sorted(root.rglob("*.py")):
                relative = path.relative_to(REPO_ROOT)
                try:
                    tree = ast.parse(self.read(relative))
                except SyntaxError as error:
                    self.fail(str(relative), error.lineno, f"does not parse: {error.msg}")
                    continue
                for node in ast.walk(tree):
                    if isinstance(node, ast.Import):
                        names = [alias.name.split(".")[0] for alias in node.names]
                    elif isinstance(node, ast.ImportFrom):
                        if node.level:
                            continue
                        names = [(node.module or "").split(".")[0]]
                    else:
                        continue
                    for name in names:
                        if name and not _stdlib_or_kodi(name):
                            self.fail(
                                str(relative),
                                node.lineno,
                                f"imports {name!r}, outside the stdlib allowlist (§11, §15.3)",
                            )

    # -- §17: an enabled adapter needs its documented spike --------------

    def enabled_adapters_documented(self) -> None:
        for path in sorted((REPO_ROOT / BACKEND / "adapters").glob("*.py")):
            text = self.read(path.relative_to(REPO_ROOT))
            if not re.search(r"^\s{4}enabled\s*=\s*True", text, re.MULTILINE):
                continue
            match = re.search(r'^\s{4}display_name\s*=\s*"([^"]+)"', text, re.MULTILINE)
            if not match:
                self.fail(
                    str(path.relative_to(REPO_ROOT)),
                    None,
                    "an enabled adapter has no display name (§9.1)",
                )
                continue
            name = match.group(1)
            documented = "".join(
                self.read(Path("docs/en") / page)
                for page in ("sources.md", "providers.md", "spike-dotoritv.md", "spike-nunoo.md")
            )
            if name not in documented and name.split(".")[0] not in documented:
                self.fail(
                    str(path.relative_to(REPO_ROOT)),
                    None,
                    f"enabled adapter {name!r} has no spike/research entry in docs/en (§17)",
                )

    def relay_is_the_media_surface(self) -> None:
        """§1, §9.2b, §9.3: the relay exists, is mounted, and is capped."""
        engine = self.read(Path("backend/krstream/relay.py"))
        api = self.read(Path("backend/krstream/api.py"))
        config = self.read(Path("backend/krstream/config.py"))
        if not engine.strip():
            self.fail("backend/krstream/relay.py", None, "the relay engine is missing (§9.2b)")
            return
        if "/v1/relay" not in api:
            self.fail("backend/krstream/api.py", None, "no /v1/relay surface (§9.3)")
        if "relay_max_streams" not in config or "relay_max_client_streams" not in config:
            self.fail("backend/krstream/config.py", None, "the relay has no caps (§9.2b.6)")
        if "RelayEngine(" not in self.read(Path("backend/krstream/__main__.py")):
            self.fail("backend/krstream/__main__.py", None, "the process builds no relay (§9.2b)")
        for name in ("host", "client"):
            if f"relay_max_{name}_streams" not in config:
                self.fail("backend/krstream/config.py", None, f"no per-{name} relay cap (§9.2b.6)")

    def egress_never_touches_the_host(self) -> None:
        """§9.2b.4, §15.10: no host network, no host PID, no privileged container."""
        compose = Path("docker-compose.yml")
        text = self.read(compose) if compose.exists() else ""
        for pattern, message in (
            (HOST_NETWORK, "host networking is forbidden for the egress container"),
            (HOST_PID, "host PID namespace is forbidden for the egress container"),
            (PRIVILEGED, "privileged mode is forbidden for the egress container"),
        ):
            if pattern.search(text):
                line = text[: pattern.search(text).start()].count("\n") + 1
                self.fail(str(compose), line, message)
        if "NET_ADMIN" not in text:
            self.fail(str(compose), None, "the egress container needs cap_add NET_ADMIN (§9.2b.4)")
        if "/dev/net/tun" not in text:
            self.fail(str(compose), None, "the egress container needs /dev/net/tun (§9.2b.4)")

    def no_media_is_written(self) -> None:
        """§1, §15.4, §15.7: a byte passes through memory; no media file is ever opened."""
        for path in sorted(BACKEND.rglob("*.py")):
            text = self.read(path)
            for number, line in enumerate(text.splitlines(), start=1):
                if line.lstrip().startswith("#"):
                    continue
                if MEDIA_DESTINATION.search(line):
                    self.fail(str(path), number, "a media destination is written on disk (§9.2b.5)")

    def docs_describe_the_relay(self) -> None:
        """§2.5: no document still says the backend never carries media."""
        for path in sorted(Path("docs").glob("*/*.md")):
            text = self.read(path)
            for number, line in enumerate(text.splitlines(), start=1):
                if STALE_NO_RELAY.search(line):
                    self.fail(str(path), number, "the document contradicts the relay (§1, §9.2b)")

    # -- shared gates -----------------------------------------------------

    def shared_gate(self, script: str) -> None:
        result = subprocess.run(
            [sys.executable, str(Path("scripts") / script)],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        if result.returncode:
            detail = (result.stderr or result.stdout).strip().splitlines()
            self.fail(f"scripts/{script}", None, detail[-1] if detail else "failed")

    # -- run --------------------------------------------------------------

    def run(self) -> int:
        self.per_source_env()
        self.adapter_urls()
        self.hardcoded_categories()
        self.enabled_adapters_have_categories()
        self.drm_branches()
        self.captured_responses()
        self.session_records()
        self.image_policy()
        self.kodi_distribution()
        self.relay_is_the_media_surface()
        self.egress_never_touches_the_host()
        self.no_media_is_written()
        self.docs_describe_the_relay()
        self.addon_imports()
        self.enabled_adapters_documented()
        self.shared_gate("check_no_secrets.py")
        self.shared_gate("check_versions.py")
        self.shared_gate("check_docs.py")

        if self.problems:
            print(f"spec-lint: {len(self.problems)} finding(s)", file=sys.stderr)
            for problem in self.problems:
                print(f"  {problem}", file=sys.stderr)
            return 1
        print("spec-lint: the tree agrees with the contract")
        return 0


if __name__ == "__main__":
    raise SystemExit(Lint().run())
