"""The account store: two proofs, one approval gate, and no plaintext credential anywhere."""

from __future__ import annotations

import pytest

from krstream.auth import (
    AuthError,
    AuthService,
    hash_api_key,
    hash_password,
    new_api_key,
    verify_password,
)
from krstream.storage import Storage


def service() -> tuple[AuthService, Storage]:
    storage = Storage(":memory:")
    return AuthService(storage), storage


def test_a_password_is_verifiable_and_never_stored_in_the_clear() -> None:
    encoded = hash_password("correct horse")
    assert "correct horse" not in encoded
    assert encoded.startswith("pbkdf2_sha256$")
    assert verify_password("correct horse", encoded) is True
    assert verify_password("wrong horse", encoded) is False
    # Two derivations of the same password differ: the salt is per account.
    assert hash_password("correct horse") != encoded


def test_a_malformed_derivation_is_simply_false() -> None:
    for encoded in ("", "plain", "pbkdf2_sha256$0$x$y", "sha1$1$x$y"):
        assert verify_password("anything", encoded) is False


def test_an_api_key_is_high_entropy_and_only_its_digest_is_stored() -> None:
    key = new_api_key()
    assert key.startswith("krs_")
    assert len(key) > 30
    assert key not in hash_api_key(key)
    assert hash_api_key(key) == hash_api_key(key + " ")


def test_the_bootstrap_admin_is_created_once_and_never_rewritten() -> None:
    auth, storage = service()
    assert auth.ensure_admin("admin", "admin") is True
    assert storage.count_admins() == 1
    assert storage.user_by_name("admin")["role"] == "admin"
    password_hash = storage.user_by_name("admin")["password_hash"]

    assert auth.ensure_admin("admin", "different") is False
    assert storage.user_by_name("admin")["password_hash"] == password_hash


def test_registration_waits_for_approval_then_both_proofs_work() -> None:
    auth, storage = service()
    auth.ensure_admin("admin", "admin")
    auth.register("Maria", "a-long-password")

    with pytest.raises(AuthError) as pending:
        auth.password_user("maria", "a-long-password")
    assert pending.value.reason == "awaiting-approval"

    user = storage.user_by_name("maria")
    auth.approve(int(user["id"]))
    proved = auth.password_user("maria", "a-long-password")
    assert proved["username"] == "Maria"

    key = auth.create_api_key(int(user["id"]))
    assert auth.api_key_user(key)["username"] == "Maria"
    auth.revoke_api_key(int(user["id"]))
    with pytest.raises(AuthError):
        auth.api_key_user(key)


def test_a_disabled_account_loses_sessions_and_both_proofs() -> None:
    auth, storage = service()
    auth.ensure_admin("admin", "admin")
    auth.register("maria", "a-long-password")
    user = storage.user_by_name("maria")
    auth.approve(int(user["id"]))
    key = auth.create_api_key(int(user["id"]))
    raw, _ = auth.open_session(int(user["id"]))

    auth.set_enabled(int(user["id"]), False)

    assert auth.session_user(raw) is None
    with pytest.raises(AuthError) as disabled:
        auth.password_user("maria", "a-long-password")
    assert disabled.value.reason == "disabled"
    with pytest.raises(AuthError):
        auth.api_key_user(key)


def test_usernames_are_folded_so_one_account_cannot_become_two() -> None:
    auth, _ = service()
    auth.register("Maria", "a-long-password")
    with pytest.raises(AuthError) as taken:
        auth.register("maria", "another-password")
    assert taken.value.reason == "username-taken"


def test_a_password_cannot_be_changed_without_the_current_one() -> None:
    auth, storage = service()
    user = auth.register("maria", "a-long-password")
    with pytest.raises(AuthError):
        auth.change_password(int(user["id"]), "wrong", "new-password")
    auth.change_password(int(user["id"]), "a-long-password", "new-password")
    assert verify_password("new-password", storage.user_by_name("maria")["password_hash"])


def test_the_last_administrator_cannot_be_removed() -> None:
    auth, storage = service()
    auth.ensure_admin("admin", "admin")
    admin = storage.user_by_name("admin")
    with pytest.raises(AuthError):
        auth.set_role(int(admin["id"]), "user")
    with pytest.raises(AuthError):
        auth.delete_user(int(admin["id"]))
