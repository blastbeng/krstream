from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent / "plugin.video.krstream" / "resources" / "lib")
)

from krstream.plugin import Plugin  # noqa: E402
from krstream.service import PlaybackService  # noqa: E402
from test_plugin import PROFILE, FakeClient, _answer, _method  # noqa: E402

from krstream import playback  # noqa: E402

URL = "https://e8.source.invalid/A/20261130/x.m3u8"


class Clock:
    """A clock a test can move; the service never reads the real one."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class Player:
    """Kodi's player, as far as the service asks: what is playing, and where."""

    def __init__(self, *, playing=True, position=30.0, total=3600.0, speed=1):
        self.playing = playing
        self.position = position
        self.total = total
        self.speed = speed
        self.played = []
        self.seeks = []

    def isPlaying(self):
        return self.playing

    def getTime(self):
        return self.position if self.playing else 0.0

    def getSpeed(self):
        return self.speed

    def getTotalTime(self):
        return self.total

    def play(self, path, item):
        assert path == item.getPath(), "the address handed to the player is the item's own"
        self.played.append(item)
        self.playing = True
        self.position = 30.0

    def seekTime(self, position):
        self.seeks.append(position)
        self.position = position


class Watch:
    def __init__(self, *, stopped=False, ended=False):
        self.stopped = stopped
        self.ended = ended


def make_service(
    *,
    client=None,
    addon,
    player=None,
    watch=None,
    clock=None,
    active=None,
    prober=None,
    item_file=None,
):
    client = client or FakeClient()
    plugin = Plugin(-1, "plugin://plugin.video.krstream/", {}, addon=addon, client=client)
    return PlaybackService(
        addon=addon,
        plugin=plugin,
        player=player,
        watch=watch,
        clock=clock or Clock(),
        active=active,
        # No test talks to the network: the proof a replacement needs is what the test decides.
        prober=prober or (lambda method, timeout=None: True),
        item_file=item_file,
        log=lambda message, level=None: None,
    )


def hand_over(label="proxy:sticky 203.0.113.7:8080", tried=()):
    playback.write_record(
        PROFILE,
        {
            "source": "dotoritv",
            "id": "a1",
            "title": "생방송 투데이",
            "url": URL,
            "method": _method(proxy=("203.0.113.7", 8080), label="sticky", via="proxy:sticky"),
            "label": label,
            "tried": list(tried),
        },
    )


def next_route():
    return _answer(_method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool"))


def test_a_route_that_stops_carrying_the_stream_is_replaced(kodi, addon):
    """A rate-limited proxy: the position froze while the player still says it is playing."""
    xbmc, _, _ = kodi
    clock = Clock()
    player = Player(position=120.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read: the watch starts
    assert player.played == []
    for _ in range(30):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    # The add-on never borrows Kodi's proxy: the replacement is a relay URL, fetched by the backend.
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route stopped carrying the stream"
    assert asked[0][1]["tried"] == ["proxy:sticky 203.0.113.7:8080"]
    note = playback.read_record(PROFILE)
    assert note["label"] == "proxy:pool 203.0.113.8:3128"
    assert note["tried"] == ["proxy:sticky 203.0.113.7:8080"]


def test_a_stream_that_closes_without_an_error_is_the_users_decision(kodi, addon):
    """Once a picture has played, a player that goes away is a stop — never a reason to restart.

    The box showed the old behaviour: pressing stop made the service treat the closed player as a
    dead route and open the next one, so the film started again from the first minute. Kodi says
    "error" with its own callback when the route dies; a plain stop is final.
    """
    clock = Clock()
    player = Player(position=300.0, total=3600.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    clock.advance(2.0)
    service.tick()  # and the stream is seen playing
    player.playing = False
    player.position = 300.0
    service.tick()

    assert player.played == []
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert playback.read_record(PROFILE) is None


def test_a_route_that_fails_under_the_player_is_replaced_where_it_died(kodi, addon):
    """An error callback is the one mid-play failure worth a swap, and the swap resumes."""
    clock = Clock()
    player = Player(position=300.0, total=3600.0)
    watch = Watch()
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=watch
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # the stream is playing at 300 s
    watch.failed = True
    player.playing = False
    service.tick()

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route failed under the player"

    # The new route is opened and then seeked to where the old one stopped, not to the first
    # minute: the replacement's first tick puts a clock on screen, the next one seeks.
    clock.advance(2.0)
    service.tick()
    clock.advance(2.0)
    service.tick()

    assert player.seeks == [300.0]
    assert service._resume is None


def test_a_stream_the_user_stopped_is_left_alone(kodi, addon):
    """A stop is a decision, not a broken route."""
    clock = Clock()
    player = Player(position=300.0, total=3600.0)
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=Watch(stopped=True)
    )
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # the stream is seen playing
    player.playing = False
    service.tick()

    assert player.played == []
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert playback.read_record(PROFILE) is None


def test_a_player_that_closes_before_any_picture_is_a_dead_route(kodi, addon):
    """Kodi drops the player on a demuxer error: no picture ever moved, so this is not a stop."""
    clock = Clock()
    player = Player(position=0.0, total=0.0)
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=Watch(stopped=True)
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    clock.advance(2.0)
    service.tick()  # the player is up, but nothing has arrived yet
    player.playing = False  # a route that cannot open the media closes the player at once
    for _ in range(12):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_a_stream_that_ends_before_any_picture_is_a_dead_route(kodi, addon):
    """Kodi reports a route that closed at the door as playback ended, not as a user cancel.

    Measured on the box: the service handed over a relay-proxy route whose stream ended before a
    single frame, Kodi raised its ended callback, and the service took it for the user cancelling
    the open and dropped the note silently — the next way was never asked for.
    """
    clock = Clock()
    player = Player(playing=False, position=0.0, total=0.0)
    watch = Watch()
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=watch
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    clock.advance(2.0)
    service.tick()  # still opening: no picture has started yet
    player.playing = False
    watch.ended = True  # the stream itself ran out before a picture
    clock.advance(2.0)
    service.tick()

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_a_stream_kodi_could_not_open_at_all_is_a_dead_route(kodi, addon):
    """Kodi reports a refused open as the stopped callback, not an error, before a picture.

    Measured on the box: the service handed over a relay route whose URL answered HTTP 428; Kodi
    closed the player at the door and raised the stopped callback with no error, and the service
    took it for the user cancelling the open and dropped the note silently — the next way was
    never asked for (§11, §9.2b.1).
    """
    clock = Clock()
    player = Player(playing=False, position=0.0, total=0.0)
    watch = Watch()
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=watch
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    clock.advance(2.0)
    service.tick()  # still opening: no picture has started yet
    player.playing = False
    watch.stopped = True  # Kodi closed the player at the door, with no error callback
    clock.advance(2.0)
    service.tick()

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_a_handed_over_route_that_never_opens_is_replaced_in_seconds(kodi, addon):
    """Kodi closes the replacement at the demuxer: the next way comes in seconds, not in 90 of them."""
    clock = Clock()
    player = Player(position=0.0)  # nothing ever moved on the first route either
    watch = Watch()
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=watch
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # the first route is seen playing
    player.playing = False
    player.position = 0.0
    watch.stopped = True
    service.tick()  # and it closes before a picture moved
    assert len(player.played) == 1
    assert watch.stopped is False, "the route just handed over starts with a clean verdict"

    player.playing = False
    clock.advance(2.0)
    service.tick()  # the replacement's note is read: its verdict starts clean
    service.plugin.client.payloads["playback_failed"] = _answer(
        _method(proxy=("203.0.113.9", 1080), label="pool2", via="proxy:pool")
    )
    watch.failed = True  # Kodi's own error callback: this one cannot open the media either
    for _ in range(8):
        clock.advance(2.0)
        service.tick()
        if len(player.played) == 2:
            break

    assert len(player.played) == 2
    assert clock.now - 1000.0 < 90.0, "the start window did not have to run out"


def test_a_route_kodi_could_not_open_is_not_taken_for_a_pause(kodi, addon):
    """A failed open leaves the player at speed 0 and no callback: the player list is the witness.

    Measured on the box after Kodi refused a relay URL: Player.GetActivePlayers is empty while the
    player object still answers speed 0, exactly like a pause. Before the first picture nothing can
    be paused, so the next way to play must be asked for instead of waiting on a picture that will
    never come.
    """
    clock = Clock()
    player = Player(playing=False, position=0.0, total=0.0, speed=0)
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, active=lambda: False
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    for _ in range(12):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"
    assert clock.now - 1000.0 < 90.0, "the start window did not have to run out"


def test_a_route_still_opening_is_not_killed_by_an_empty_player_list(kodi, addon):
    """A player that has not been created yet is not a verdict either: the window still applies."""
    clock = Clock()
    player = Player(playing=False, position=0.0, total=0.0, speed=1)
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, active=lambda: False
    )
    hand_over()

    service.tick()
    for _ in range(4):  # eight seconds of a slow open
        clock.advance(2.0)
        service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is not None


def test_a_stream_that_reached_its_end_is_not_replaced(kodi, addon):
    clock = Clock()
    player = Player(position=3595.0, total=3600.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # the stream is seen playing
    player.playing = False
    service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is None


def test_a_route_that_never_starts_is_replaced_after_the_start_window(kodi, addon):
    """The client asks for the next way by itself when the handed route never comes up."""
    clock = Clock()
    player = Player(playing=False)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    clock.advance(30.0)
    service.tick()  # still inside the window: Kodi may simply be opening the stream
    assert player.played == []

    clock.advance(90.0)
    service.tick()

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_when_no_route_is_left_the_message_names_what_was_tried(kodi, addon):
    _, xbmcgui, _ = kodi
    clock = Clock()
    player = Player(playing=False)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = {
        "exhausted": True,
        "tried": ["proxy:sticky 203.0.113.7:8080"],
        "methods": [],
        "reason": "no route left",
    }
    hand_over()

    service.tick()
    clock.advance(120.0)
    service.tick()

    assert player.played == []
    assert xbmcgui.NOTIFICATIONS[-1][1] == ("Playback stopped: every route failed (proxy:sticky)")
    assert playback.read_record(PROFILE) is None


def test_a_note_from_a_finished_session_is_cleared_when_nothing_plays(kodi, addon):
    clock = Clock()
    player = Player(playing=False)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    hand_over()

    service.tick()
    clock.advance(600.0)
    service.tick()

    assert playback.read_record(PROFILE) is None
    assert player.played == []


def test_a_proxy_that_only_trickles_picture_is_replaced(kodi, addon):
    """The rate-limited proxy: the player stays up, but the clock crawls. A freeze watch misses it."""
    xbmc, _, _ = kodi
    clock = Clock()
    player = Player(position=100.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read, the window starts here
    for _ in range(60):
        clock.advance(5.0)
        player.position += 0.5  # 1 second of picture every 10 seconds of waiting
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route is starving"
    assert playback.read_record(PROFILE)["label"] == "proxy:pool 203.0.113.8:3128"


def test_a_route_that_keeps_real_time_is_left_alone(kodi, addon):
    clock = Clock()
    player = Player(position=100.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    hand_over()

    service.tick()
    for _ in range(180):  # three minutes of real-time playback
        clock.advance(2.0)
        player.position += 2.0
        service.tick()

    assert player.played == []
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]


def test_a_stream_the_user_paused_is_not_taken_for_a_dead_route(kodi, addon):
    clock = Clock()
    player = Player(position=100.0, speed=0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    hand_over()

    service.tick()
    for _ in range(60):
        clock.advance(2.0)
        service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is not None


def test_a_route_that_stops_answering_before_video_starts_is_replaced(kodi, addon):
    """Kodi keeps the player open and says "not playing" while it buffers: the note must survive."""
    clock = Clock()
    player = Player(position=0.0, total=0.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    clock.advance(2.0)
    service.tick()  # and the stream is seen playing
    player.playing = False  # the proxy stopped answering: the player is open, nothing arrives
    for _ in range(12):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_the_box_proxy_is_never_borrowed_for_a_relay_route(kodi, addon):
    """All egress happens in the backend, so Kodi's own proxy settings are never touched."""
    xbmc, _, _ = kodi
    clock = Clock()
    player = Player(position=100.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    for _ in range(60):
        clock.advance(5.0)
        player.position += 0.5  # the first route starves and is replaced
        service.tick()
        if player.played:
            break
    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == ""

    clock.advance(2.0)
    player.position += 2.0
    service.tick()  # the replacement is read
    clock.advance(2.0)
    player.position += 2.0
    service.tick()  # and seen playing before the user stops it

    service._watch = Watch(stopped=True)  # the user stops the stream
    player.playing = False
    clock.advance(1.0)
    service.tick()

    assert xbmc.KODI_SETTINGS["network.usehttpproxy"] is False
    assert xbmc.KODI_SETTINGS["network.httpproxyserver"] == ""


def test_a_dead_replacement_is_never_handed_to_the_player(kodi, addon):
    """A route handed to Kodi is a route that answered: a dead one is its "Playback failed" dialog.

    The loop the viewer saw was one dialog per route, because the service used to give the player
    every candidate in turn. The proof now happens in the service, and only what answers is opened.
    """
    clock = Clock()
    player = Player(position=120.0)
    refused = []

    def prober(method, timeout=None):
        refused.append(method["url"])
        return "dead" not in method["url"]

    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, prober=prober
    )
    dead = {
        **_method(proxy=("203.0.113.7", 8080), label="dead", via="proxy:dead"),
        "url": "https://e8.source.invalid/A/20261130/dead.m3u8",
    }
    live = _method(proxy=("203.0.113.8", 3128), label="pool", via="proxy:pool")
    service.plugin.client.payloads["playback_failed"] = _answer(dead, live)
    hand_over()

    service.tick()
    for _ in range(40):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    assert player.played[0].getPath() == live["url"], "only the route that answered is opened"
    assert "https://e8.source.invalid/A/20261130/dead.m3u8" in refused


def test_no_replacement_answering_ends_with_one_message_not_a_dialog(kodi, addon):
    """Nothing answers: the note is cleared and the player is never asked to open anything."""
    _xbmc, xbmcgui, _ = kodi
    clock = Clock()
    player = Player(playing=False)
    service = make_service(
        client=FakeClient(),
        addon=addon,
        player=player,
        clock=clock,
        prober=lambda method, timeout=None: False,
    )
    service.plugin.client.payloads["playback_failed"] = _answer(
        _method(proxy=("203.0.113.9", 1), label="pool", via="proxy:pool")
    )
    hand_over()

    service.tick()
    clock.advance(120.0)
    service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is None
    assert xbmcgui.NOTIFICATIONS[-1][0] == "krstream"


class Answering(FakeClient):
    """A backend that offers a fresh route per call and, at the end, its exhausted verdict."""

    def __init__(self, routes: int):
        super().__init__()
        self.routes = routes
        self.offered = 0

    def playback_failed(self, source, item_id, **kwargs):
        self.calls.append(("playback_failed", {**kwargs, "source": source, "item_id": item_id}))
        if self.routes <= 0:
            return {"exhausted": True, "tried": list(kwargs.get("tried") or [])}
        self.routes -= 1
        self.offered += 1
        port = 3000 + self.offered
        label = f"pool{port}"
        return _answer(_method(proxy=("203.0.113.8", port), label=label, via=f"proxy:{label}"))


def test_a_swap_chain_keeps_walking_while_the_backend_answers(kodi, addon):
    """The ladder is the backend's to end: a chain of stalls is not a verdict while routes remain.

    Measured on the box: each route of a source played for a while and stopped, and the service
    ended the click after six swaps with proven routes still in the answer (§9.2b.1).
    """
    clock = Clock()
    player = Player(position=120.0)
    service = make_service(client=Answering(routes=10), addon=addon, player=player, clock=clock)
    hand_over()

    for _ in range(600):
        clock.advance(2.0)
        service.tick()
        if len(player.played) >= 8:
            break

    assert len(player.played) >= 8, "the walk continues while the backend keeps answering"
    assert playback.read_record(PROFILE) is not None


def test_the_backends_exhausted_verdict_ends_the_chain_with_one_message(kodi, addon):
    """Only the backend may end the ladder: its verdict is one message, not another dead open."""
    xbmcgui = kodi[1]
    clock = Clock()
    player = Player(position=120.0)
    service = make_service(client=Answering(routes=0), addon=addon, player=player, clock=clock)
    hand_over()

    for _ in range(120):
        clock.advance(2.0)
        service.tick()
        if playback.read_record(PROFILE) is None:
            break

    assert player.played == []
    assert playback.read_record(PROFILE) is None
    assert xbmcgui.NOTIFICATIONS[-1][0] == "krstream"


def test_a_note_for_another_item_is_forgotten(kodi, addon):
    """Kodi's player is one object: a note must only be followed while it is our item playing."""
    clock = Clock()
    player = Player(position=100.0)
    service = make_service(
        client=FakeClient(),
        addon=addon,
        player=player,
        clock=clock,
        item_file=lambda: "plugin://plugin.video.krstream/?action=play&source=nunoo&id=b9",
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    for _ in range(20):
        clock.advance(2.0)
        service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is None
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]


def test_our_own_item_keeps_its_note(kodi, addon):
    clock = Clock()
    player = Player(position=100.0)
    service = make_service(
        client=FakeClient(),
        addon=addon,
        player=player,
        clock=clock,
        item_file=lambda: "plugin://plugin.video.krstream/?action=play&source=dotoritv&id=a1",
    )
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()

    assert playback.read_record(PROFILE) is not None


def test_a_stop_left_on_the_player_is_not_read_as_the_next_route_dying(kodi, addon):
    """The stop that made the next film start at the first minute: Kodi's one player kept the flag.

    After a stop, the callback stays set on the single player object. A new hand-over starts with
    a clean verdict, so its first seconds are not mistaken for a dead open and reopened.
    """
    clock = Clock()
    player = Player(playing=False, position=0.0)
    service = make_service(
        client=FakeClient(),
        addon=addon,
        player=player,
        clock=clock,
        watch=Watch(stopped=True),
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    for _ in range(10):  # twenty seconds of opening: longer than the dead-open window
        clock.advance(2.0)
        service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is not None


def test_a_user_stop_wins_over_an_error_kodi_reports_while_closing(kodi, addon):
    """A relay's aborted read is reported as an error too: the stop is still the user's decision."""
    clock = Clock()
    player = Player(position=300.0, total=3600.0)
    watch = Watch()
    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, watch=watch
    )
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # a picture is playing
    player.playing = False
    watch.stopped = True
    watch.failed = True  # ffmpeg reports the aborted read as an error
    service.tick()

    assert player.played == []
    assert playback.read_record(PROFILE) is None


def test_a_swap_chain_keeps_the_point_the_first_stop_recorded(kodi, addon):
    """The second swap has no picture of its own: it resumes where the first one stopped."""
    service = make_service(client=FakeClient(), addon=addon, player=Player(), clock=Clock())
    assert service._resume_point({"resume_at": 300.0}) == 300.0
    assert service._resume_point({"resume_at": 5.0}) is None


def test_a_slow_start_is_not_counted_against_a_route_that_plays_at_rate(kodi, addon):
    """Measured on the box: 19.9 s of picture in a 40 s window that included the buffering.

    A proxied route needs tens of seconds before its first frame; counting the open as delivered
    nothing swapped a route that was playing at real time. The window starts with the picture.
    """
    clock = Clock()
    player = Player(position=0.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read with the clock at zero and no picture yet
    clock.advance(21.0)
    service.tick()  # twenty-one seconds of buffering
    player.position = 0.1
    service.tick()  # the first frame
    service.tick()  # a window of its own from here

    for _ in range(5):  # twenty seconds of real-time picture, judged at the old 40 s mark
        clock.advance(4.0)
        player.position += 4.0
        service.tick()

    assert player.played == [], "a route delivering real time is never swapped for its start-up"
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]


def test_the_open_that_precedes_the_first_picture_is_not_a_stalled_clock(kodi, addon):
    """Measured on the box (v0.36.18): the first playing tick arrived 26 s after the open.

    Kodi holds the item without playing while a stream buffers, so nothing watches the clock then.
    The tick that first saw ``isPlaying()`` carry a negative position (the clock is not known yet)
    and the service judged it against the time since the open — the stall window was already spent
    by the buffering, so a working route was swapped half a second after its first frame, and the
    route it was handed answered 502: the film never played. The stall clock starts with the
    picture, not with the open.
    """
    clock = Clock()
    player = Player(position=0.0)
    player.playing = False
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read: Kodi is still opening the stream
    for _ in range(14):  # twenty-eight seconds of buffering, the player holding but not playing
        clock.advance(2.0)
        service.tick()
    assert player.played == []

    player.playing = True
    player.position = -1.0  # the first playing tick, Kodi rebuilding its clock
    clock.advance(2.0)
    service.tick()
    player.position = 0.0
    clock.advance(2.0)
    service.tick()
    for _ in range(15):  # thirty seconds of real-time picture
        clock.advance(2.0)
        player.position += 2.0
        service.tick()

    assert player.played == [], "the open is not the stream: a playing route is never swapped"
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]


def test_a_clock_that_stays_unknown_after_the_picture_is_still_a_stopped_route(kodi, addon):
    """The fix above must not turn a dead clock into an endless wait after playback began."""
    clock = Clock()
    player = Player(position=120.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    clock.advance(2.0)
    service.tick()  # playing at 120 s
    player.position = -1.0
    for _ in range(15):  # thirty seconds with no clock at all
        clock.advance(2.0)
        service.tick()

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route stopped carrying the stream"


def test_a_route_still_at_the_first_second_is_opening_not_stalled(kodi, addon):
    """Measured on the box (v0.37.1): isPlaying() turns true ~2 s after the open, the clock reads 0.

    The CDN's MP4 needed ~30 s before ffmpeg produced its first frame, so the stall clock spent
    its 25 s on the open and the service swapped a direct route that was about to play — the swap
    closed the player, Kodi logged a demuxer error, and the chain that followed never played. The
    picture has not begun until the position moves; until then only the start window judges.
    """
    clock = Clock()
    player = Player(position=0.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()  # the note is read
    for _ in range(16):  # thirty-two seconds of index reading, the player already "playing"
        clock.advance(2.0)
        service.tick()
    assert player.played == [], "an open is not a stall: no swap before the first frame"

    player.position = 0.5
    clock.advance(2.0)
    service.tick()  # the first frame
    for _ in range(15):  # thirty seconds of real-time picture
        clock.advance(2.0)
        player.position += 2.0
        service.tick()

    assert player.played == []
    assert not [call for call in service.plugin.client.calls if call[0] == "playback_failed"]


def test_a_route_whose_clock_never_leaves_zero_is_replaced_after_the_start_window(kodi, addon):
    """The fix above must not turn a stream that never starts into an endless wait."""
    clock = Clock()
    player = Player(position=0.0)
    service = make_service(client=FakeClient(), addon=addon, player=player, clock=clock)
    service.plugin.client.payloads["playback_failed"] = next_route()
    hand_over()

    service.tick()
    for _ in range(50):  # a hundred seconds at the first second: nothing is coming
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    asked = [call for call in service.plugin.client.calls if call[0] == "playback_failed"]
    assert asked and asked[0][1]["error"] == "route did not play"


def test_the_note_keeps_what_the_service_reads_and_no_capability_of_the_click(kodi, addon):
    """A hand-over is a file on disk, so the click's credentials do not travel into it.

    The method behind a route is where a relay token, the source's headers and a session cookie
    live (§9.2b.5, §13.1). The service reads the item, the address Kodi was handed, the route's name
    and the dead ones — so that is all the note carries, written readable by its owner alone.
    """
    import xbmcvfs

    playback.write_record(
        PROFILE,
        {
            "source": "dotoritv",
            "id": "a1",
            "title": "생방송 투데이",
            "url": URL,
            "method": {
                "url": URL,
                "relay_token": "tok_5f2c1d",
                "relay_base": "https://relay.invalid/v1/relay",
                "headers": {"Referer": "https://source.invalid/", "Cookie": "PHPSESSID=abc"},
            },
            "label": "relay-proxy:pool 203.0.113.9:3128",
            "tried": [],
        },
    )

    path = Path(xbmcvfs.translatePath(PROFILE)) / playback.RECORD_NAME
    raw = path.read_text(encoding="utf-8")
    for secret in ("tok_5f2c1d", "relay_token", "relay_base", "Referer", "PHPSESSID"):
        assert secret not in raw
    assert path.stat().st_mode & 0o077 == 0
    note = playback.read_record(PROFILE)
    assert note["url"] == URL
    assert note["label"] == "relay-proxy:pool 203.0.113.9:3128"
    assert "method" not in note


def test_a_relay_replacement_is_probed_with_the_relays_own_budget(kodi, addon):
    """The backend may spend its open budget proving a relay route; the probe must allow it."""
    from krstream import probe

    clock = Clock()
    player = Player(position=120.0)
    budgets = []

    def prober(method, timeout=None):
        budgets.append(timeout)
        return True

    service = make_service(
        client=FakeClient(), addon=addon, player=player, clock=clock, prober=prober
    )
    relay = {
        "kind": "relay",
        "url": "http://127.0.0.1:8787/v1/relay/" + "a" * 43,
        "headers": {},
        "is_direct": True,
        "drm": None,
        "proxy": None,
        "via": "relay",
        "relay_token": "a" * 43,
        "subtitles": [],
    }
    service.plugin.client.payloads["playback_failed"] = _answer(relay)
    hand_over()

    service.tick()
    for _ in range(40):
        clock.advance(2.0)
        service.tick()
        if player.played:
            break

    assert len(player.played) == 1
    assert budgets and budgets[0] >= probe.RELAY_TIMEOUT
