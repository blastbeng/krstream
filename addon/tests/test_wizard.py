"""The first-run wizard (§11): language, address, optional extras, connection check.

Every dialog answer is scripted in the stand-in Kodi modules (``xbmcgui.SELECT_ANSWERS`` and
``xbmcgui.INPUT_ANSWERS``), so the tests follow exactly what the user would be asked, in order.
The rules under test are the contract's: the wizard stands before any menu on a fresh install and
on the reset switch, the chosen language applies immediately, a failed or cancelled step never
blanks or replaces a stored value, and a stored value is pre-filled when the wizard runs again.
"""

from __future__ import annotations

import sys

from krstream.state import Cursor
from krstream.wizard import DEFAULT_ADDRESS, Wizard, due

from krstream.api import ApiError

PROFILE = "special://profile/addon_data/plugin.video.krstream/"


def _gui():
    return sys.modules["xbmcgui"]


def _settings(**values):
    store = sys.modules["xbmcaddon"].SETTINGS
    store.clear()
    store.update(values)
    return store


def _answers(*, selects=(), inputs=()):
    _gui().SELECT_ANSWERS[:] = list(selects)
    _gui().INPUT_ANSWERS[:] = list(inputs)


def _accepting():
    calls = []

    def check():
        calls.append(True)
        return {"version": "0.37.21"}

    check.calls = calls
    return check


def test_a_fresh_install_is_offered_the_wizard_due(addon):
    state = Cursor(PROFILE)
    _settings()
    assert due(addon, state) is True
    _settings(backend_url="http://backend.invalid:8080")
    assert due(addon, state) is False
    # The reset switch asks for it again, whatever is stored and whatever ran before.
    state.set(wizard_done=True)
    assert due(addon, state) is False
    _settings(backend_url="http://backend.invalid:8080", reset_wizard="true")
    assert due(addon, state) is True


def test_welcome_language_address_extras_and_verification(addon):
    state = Cursor(PROFILE)
    _settings()
    # Language: Italiano (index 3). Address typed in full. Extras skipped. Check passes.
    _answers(selects=[3, 3], inputs=["https://krstream.example.org"])
    check = _accepting()
    Wizard(addon, check=check, state=state).run()

    dialogs = _gui().DIALOGS
    # Welcome is the very first thing on screen, before any menu exists (§11).
    assert dialogs[0][0] == "krstream"
    assert "Welcome to krstream" in dialogs[0][1]
    # The language answer was written at once, so the extras menu is already in Italian.
    assert addon.getSetting("language") == "it"
    extras = next(entry for entry in dialogs if entry[0] == "select" and "facoltativa" in entry[1])
    assert extras[1] == "Configurazione facoltativa: scegli cosa cambiare, o termina"
    # The address prompt started at the documented LAN default and stored what was typed.
    prompt = next(entry for entry in dialogs if entry[0] == "input")
    assert prompt[2] == DEFAULT_ADDRESS
    assert addon.getSetting("backend_url") == "https://krstream.example.org"
    # Verified honestly, in the chosen language, and the wizard is done.
    assert check.calls == [True]
    assert dialogs[-1][0] == "krstream"
    assert dialogs[-1][1] == "Connesso al backend krstream. Configurazione completata."
    assert state.get("wizard_done") is True


def test_an_unusable_address_is_named_and_the_typed_value_comes_back(addon):
    state = Cursor(PROFILE)
    _settings()
    _answers(
        selects=[0, 3],
        inputs=["http://host.example:9000/some/path", "host.example:9000"],
    )
    Wizard(addon, check=_accepting(), state=state).run()
    dialogs = _gui().DIALOGS
    texts = [entry[1] for entry in dialogs if len(entry) == 2]
    assert any("cannot be used" in text for text in texts), "the refusal named the problem"
    inputs = [entry for entry in dialogs if entry[0] == "input"]
    assert inputs[0][2] == DEFAULT_ADDRESS
    assert inputs[1][2] == "http://host.example:9000/some/path"
    assert addon.getSetting("backend_url") == "host.example:9000"


def test_a_cancelled_address_keeps_what_is_stored(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", reset_wizard="true")
    # Address cancelled (empty answer); extras dismissed with Back -> check and finish.
    _answers(selects=[0], inputs=[""])
    Wizard(addon, check=_accepting(), state=state).run()
    assert addon.getSetting("backend_url") == "http://stored.example:8080"


def test_sign_in_shows_the_lan_qualifiers_and_saves_the_key(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", reset_wizard="true")
    _answers(
        selects=[0, 0, 0, 3],  # language auto, extras: sign-in, method: API key, finish
        inputs=["http://stored.example:8080", "krs_new"],
    )
    Wizard(addon, check=_accepting(), state=state).run()
    dialogs = _gui().DIALOGS
    texts = [entry[1] for entry in dialogs if len(entry) == 2]
    assert any("LAN, a VPN and the internet" in text for text in texts)
    assert addon.getSetting("auth_method") == "api_key"
    assert addon.getSetting("api_key") == "krs_new"


def test_password_sign_in_shows_both_qualifiers_and_saves_the_account(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", reset_wizard="true")
    _answers(
        selects=[0, 0, 1, 3],  # language auto, extras: sign-in, method: password, finish
        inputs=["http://stored.example:8080", "viewer", "secret-pw"],
    )
    Wizard(addon, check=_accepting(), state=state).run()
    dialogs = _gui().DIALOGS
    texts = [entry[1] for entry in dialogs if len(entry) == 2]
    assert any("Accepted only from the LAN or a VPN" in text for text in texts)
    assert any("refused when it arrives over the internet" in text for text in texts)
    assert addon.getSetting("auth_method") == "password"
    assert addon.getSetting("username") == "viewer"
    assert addon.getSetting("password") == "secret-pw"
    # The password field is asked for as a masked keyboard.
    password_prompt = [entry for entry in dialogs if entry[0] == "input"][-1]
    assert password_prompt[1] == "Password"


def test_extras_prefill_the_stored_values_when_the_wizard_runs_again(addon):
    state = Cursor(PROFILE)
    _settings(
        backend_url="http://stored.example:8080",
        language="ko",
        auth_method="password",
        username="viewer",
        password="pw",
        api_key="krs_old",
        cache_ttl="120",
        self_update="false",
        reset_wizard="true",
    )
    # Keep every prompt's prefilled value except the extras menu, which opens sign-in then finishes.
    _answers(selects=[2, 0, 1, 0, 3], inputs=["http://stored.example:8080", "viewer", "pw"])
    Wizard(addon, check=_accepting(), state=state).run()
    dialogs = _gui().DIALOGS
    language_select = next(
        entry for entry in dialogs if entry[0] == "select" and entry[1] == "언어"
    )
    assert language_select[3] == 2  # preselect: ko
    inputs = [entry for entry in dialogs if entry[0] == "input"]
    assert inputs[0][2] == "http://stored.example:8080"
    assert inputs[1][2] == "viewer"
    assert inputs[2][2] == "pw"


def test_cache_lifetime_is_validated_and_saved(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", cache_ttl="120", reset_wizard="true")
    # Extras: cache (1) with an invalid value, cache again with a good one, then finish.
    _answers(
        selects=[0, 1, 1, 3],
        inputs=["http://stored.example:8080", "9999", "600"],
    )
    Wizard(addon, check=_accepting(), state=state).run()
    dialogs = _gui().DIALOGS
    texts = [entry[1] for entry in dialogs if len(entry) == 2]
    assert any("between 0 and 3600" in text for text in texts)
    assert addon.getSetting("cache_ttl") == "600"


def test_bad_cache_value_leaves_the_stored_one_untouched(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", cache_ttl="120", reset_wizard="true")
    _answers(selects=[0, 1, 3], inputs=["http://stored.example:8080", "not-a-number"])
    Wizard(addon, check=_accepting(), state=state).run()
    assert addon.getSetting("cache_ttl") == "120"


def test_self_update_switch_is_saved(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", self_update="true", reset_wizard="true")
    _answers(selects=[0, 2, 1, 3], inputs=["http://stored.example:8080"])
    Wizard(addon, check=_accepting(), state=state).run()
    assert addon.getSetting("self_update") == "false"


def test_a_failed_check_names_what_failed_keeps_everything_and_retries(addon):
    state = Cursor(PROFILE)
    _settings(
        backend_url="http://stored.example:8080",
        auth_method="api_key",
        api_key="krs_keep",
        username="viewer",
        password="pw",
        reset_wizard="true",
    )
    calls = []

    def check():
        calls.append(True)
        if len(calls) == 1:
            raise ApiError("unreachable")
        return {"version": "0.37.21"}

    _answers(selects=[0, 3, 0], inputs=["http://stored.example:8080"])
    Wizard(addon, check=check, state=state).run()
    dialogs = _gui().DIALOGS
    failure = [
        entry
        for entry in dialogs
        if entry[0] == "select" and entry[1].startswith("The backend cannot be reached")
    ]
    assert failure, "the check named what failed"
    assert failure[0][2] == ["Try again", "Close"]
    assert calls == [True, True]
    # Nothing the user had stored was blanked, reset or replaced by the failed check.
    assert addon.getSetting("backend_url") == "http://stored.example:8080"
    assert addon.getSetting("api_key") == "krs_keep"
    assert addon.getSetting("username") == "viewer"
    assert addon.getSetting("password") == "pw"
    assert state.get("wizard_done") is True
    assert addon.getSetting("reset_wizard") == "false"


def test_closing_after_a_failed_check_still_keeps_every_value(addon):
    state = Cursor(PROFILE)
    _settings(backend_url="http://stored.example:8080", api_key="krs_keep", reset_wizard="true")

    def check():
        raise ApiError("unauthorized", status=403)

    _answers(selects=[0, 3, 1], inputs=["http://stored.example:8080"])
    Wizard(addon, check=check, state=state).run()
    dialogs = _gui().DIALOGS
    assert any("rejected your credentials" in entry[1] for entry in dialogs if entry[0] == "select")
    assert addon.getSetting("api_key") == "krs_keep"
    assert addon.getSetting("backend_url") == "http://stored.example:8080"
    assert state.get("wizard_done") is True


def test_plugin_runs_the_wizard_before_the_first_menu_and_only_once(kodi, addon):
    from test_plugin import FakeClient, make_plugin

    xbmcgui, xbmcplugin = kodi[1], kodi[2]
    state = Cursor(PROFILE)
    store = _settings()
    client = FakeClient()
    client.payloads["sources"] = {"sources": []}
    _answers(
        selects=[0, 3],
        inputs=["http://backend.invalid:8080"],
    )
    make_plugin("", client=client, addon=addon, cursor=state).run()
    # Welcome first, then the menu.
    assert xbmcgui.DIALOGS[0][0] == "krstream"
    assert "Welcome to krstream" in xbmcgui.DIALOGS[0][1]
    assert store["backend_url"] == "http://backend.invalid:8080"
    assert state.get("wizard_done") is True
    assert xbmcplugin.END_OF_DIRECTORY[-1] == (7, True)

    # Next start: no wizard, straight to the menu.
    xbmcgui.DIALOGS.clear()
    xbmcplugin.DIRECTORIES.clear()
    make_plugin("", client=client, addon=addon, cursor=state).run()
    assert all(entry[0] != "krstream" or "Welcome" not in entry[1] for entry in xbmcgui.DIALOGS)
    assert xbmcplugin.DIRECTORIES, "the menu was still built"

    # The reset switch asks for the wizard again on the next start and clears itself once done.
    store["reset_wizard"] = "true"
    xbmcgui.DIALOGS.clear()
    _answers(selects=[0, 3], inputs=["http://backend.invalid:8080"])
    make_plugin("", client=client, addon=addon, cursor=state).run()
    assert "Welcome to krstream" in xbmcgui.DIALOGS[0][1]
    assert store["reset_wizard"] == "false"
