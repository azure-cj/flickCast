"""Tests flicks to a side while a window fills the screen: what they skip, and what they show."""

import ctypes
import dataclasses
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from tests.test_laptop import SCREEN, TV
from tests.test_ring import FakeDesk, FakePage, FakePlayer as FakeMedia

import glass
import media
import skips
from desktop import wait_until
from media import Now

FILM, SONG = "The Long Sail - Edge", "Weekend trips - Edge"


class FakeThing:
    """Something of Windows, with an answer for every place in its table."""

    def __init__(self, **answers):
        self.answers = {int(place[1:]): answer for place, answer in answers.items()}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass

    def ask(self, place, kind=None):
        return self.answers[place]

    get = text = ask


class FakePlayer(FakeThing):
    """A player as Windows describes it, which notes what it is told to do."""

    def __init__(self, state=media.PLAYING, at=300.0, length=600.0, can="seek", speed=1.0, app="MSEdge", ago=0.0, does=1):
        now = time.time() + media.SINCE_1601
        line = FakeThing(_6=0, _7=round(length * media.TICKS), _10=round(at * media.TICKS), _11=round((now - ago) * media.TICKS))
        can = FakeThing(_12="next" in can, _13="previous" in can, _20="seek" in can)
        super().__init__(_6=app, _8=line, _9=FakeThing(_6=can, _7=state, _10=FakeThing(_6=speed)))
        self.told, self.does = [], does

    def wait_for(self, place, seconds, *numbers, kind=None):
        if place == 7:
            return FakeThing(_6="North Pier ", _9="The Night Ferry")
        self.told.append((place, *(round(n / media.TICKS) for n in numbers)))
        return self.does


class MediaCase(unittest.TestCase):
    def flick(self, way, player, title=FILM, program="msedge"):
        @contextmanager
        def current(seconds=1.0):
            yield player

        with mock.patch.object(media, "_current", current):
            return media.skip(way, title, program)

    def test_skips_ten_seconds_in_a_film(self):
        for way, told in ((1, 310), (-1, 290)):
            player = FakePlayer()
            now = self.flick(way, player)
            self.assertEqual((now.kind, now.moved, round(now.at)), ("film", 10 * way, told))
            self.assertEqual(player.told, [(media.SEEK, told)])

    def test_a_player_tells_where_it_is_only_now_and_then(self):
        for more, told in (({}, 330), ({"speed": 1.5}, 340), ({"state": media.PAUSED}, 310)):
            player = FakePlayer(ago=20, **more)
            self.flick(1, player)
            self.assertEqual(player.told, [(media.SEEK, told)])

    def test_stays_inside_the_film(self):
        for at, way, moved, told in ((4, -1, -4, [(media.SEEK, 0)]), (0, -1, 0, []), (595, 1, 4, [(media.SEEK, 599)]), (599.6, 1, 0, [])):
            player = FakePlayer(at=at)
            self.assertEqual((self.flick(way, player).moved, player.told), (moved, told))

    def test_goes_to_another_song(self):
        for way, place in ((1, media.NEXT), (-1, media.PREVIOUS)):
            player = FakePlayer(length=200, can="seek next previous")
            now = self.flick(way, player, SONG)
            self.assertEqual((now.kind, now.name), ("song", ("North Pier", "The Night Ferry")))
            self.assertEqual(player.told, [(place,)])

    def test_tells_films_and_songs_apart(self):
        everything = {"seek": True, "next": True, "previous": True}
        for now, kind in (
            (media.Now(7200, **everything), "film"),  # an episode, with others before and after it
            (media.Now(200, **everything), "song"),
            (media.Now(200, seek=True), "film"),  # a short video
            (media.Now(0, next=True, previous=True), "song"),
            (media.Now(0, seek=True), None),  # a live stream
            (media.Now(200), None),  # an advert
            (media.Now(200, **everything, window="How to sail - YouTube - Edge"), "film"),
            (media.Now(200, **everything, window="North Pier - YouTube Music - Edge"), "song"),
        ):
            self.assertEqual(now.kind, kind, now)

    def test_a_paused_film_only_in_the_window_in_front(self):
        for title, program, moved in ((FILM, "msedge", True), (FILM, "notepad", False), ("", "", False)):
            player = FakePlayer(state=media.PAUSED)
            self.assertEqual((bool(self.flick(1, player, title, program)), bool(player.told)), (moved, moved))
        store = "SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify"
        self.assertTrue(self.flick(1, FakePlayer(state=media.PAUSED, app=store), "Spotify", "Spotify"))

    def test_what_never_ends_is_left_alone(self):
        for length in (0, 90_000):
            player = FakePlayer(length=length)
            self.assertIsNone(self.flick(1, player))
            self.assertEqual(player.told, [])

    def test_netflix_gets_its_own_keys(self):
        pressed = []
        with mock.patch.object(media.desktop, "press_arrow", lambda right: pressed.append(right) or True):
            for title, program, keys in (("Netflix - Edge", "msedge", [True, False]), ("Netflix plans", "notepad", [])):
                player = FakePlayer()
                moved = [self.flick(way, player, title, program).moved for way in (1, -1)]
                self.assertEqual((moved, pressed, len(player.told)), ([10, -10], keys, 2 - len(keys)))
                pressed.clear()

    def test_the_name_of_what_plays_now(self):
        """While a player loads the next song, Windows can name one that was paused yesterday."""
        for state, name in ((media.PLAYING, ("North Pier", "The Night Ferry")), (media.PAUSED, ("", ""))):
            @contextmanager
            def current(seconds=1.0):
                yield FakePlayer(state=state)

            with mock.patch.object(media, "_current", current):
                self.assertEqual(media.name(), name)

    def test_a_name_for_the_program_of_a_window(self):
        for path, name in ((r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", "msedge"), ("", ""),
                           (r"C:\Program Files\WindowsApps\Microsoft.ZuneVideo_10.22_x64__8wekyb3d8bbwe\Video.UI.exe", "Microsoft.ZuneVideo")):
            with mock.patch.object(glass.windows, "_program", lambda hwnd: path):
                self.assertEqual(glass.windows.title_and_program(0)[1], name)

    def test_nothing_plays_or_nothing_answers(self):
        self.assertIsNone(self.flick(1, None))
        self.assertIsNone(self.flick(1, FakePlayer(does=0)))
        with mock.patch.object(media, "_current", side_effect=OSError("gone")):
            self.assertEqual((media.skip(1), media.look(), media.name(), media.playing()), (None, None, ("", ""), None))


class NotingGlass(glass.Glass):
    """Notes what it gets, and shows nothing."""

    def __init__(self):
        super().__init__()
        self.stays = []

    def _show(self, place, item):
        self._shown[place] = item

    def skip(self, screen, scale, picture, stays, way):
        super().skip(screen, scale, picture, stays, way)
        self.stays.append(stays)


class SkipsCase(unittest.TestCase):
    """What a flick says on the screen."""

    def setUp(self):
        for name, value in (("HINT_WAITS", 0), ("RESTARTED", 0.25), ("FOLLOWS", 0.6)):
            patch = mock.patch.object(skips, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.file = Path(self.enterContext(tempfile.TemporaryDirectory())) / "skipped.txt"
        self.page, self.player = FakePage(), FakeMedia()
        self.skips = self.make()
        self.addCleanup(lambda: self.skips.clear())

    def make(self):
        return skips.Skips(self.page, FakeDesk("Film"), self.player, NotingGlass(), self.file)

    def flick(self, way):
        said = self.skips.skip(way, SCREEN, False)
        return (*self.said(), said)

    def said(self):
        shown = self.page.last("skip")
        return shown["words"], shown["first"], shown["second"]

    def test_adds_up_the_seconds_of_a_film(self):
        self.player.now = Now(7380, 4360, seek=True)
        self.assertEqual(self.flick(1), ("+10 s", "1:12:50", "of 2:03:00", "10 s on."))
        self.assertEqual(self.flick(1)[:2], ("+20 s", "1:13:00"))
        self.assertEqual(self.flick(-1)[:2], ("\N{MINUS SIGN}10 s", "1:12:50"))
        self.assertAlmostEqual(self.page.last("skip")["part"], 4370 / 7380)
        self.skips._last = (*self.skips._last[:2], time.monotonic() - 0.01, -10)  # the shape has left
        self.assertEqual(self.flick(-1)[0], "\N{MINUS SIGN}10 s")

    def test_counts_only_what_really_moved(self):
        self.player.now = Now(600, 14, seek=True)
        self.assertEqual([self.flick(-1)[0] for _ in range(3)], ["\N{MINUS SIGN}10 s", "\N{MINUS SIGN}14 s", "\N{MINUS SIGN}14 s"])
        self.skips.clear()
        self.assertEqual(self.flick(-1), ("At the start", "0:00", "of 10:00", "Already at the start."))
        self.player.now = Now(600, 600, seek=True)
        self.assertEqual(self.flick(1), ("At the end", "10:00", "of 10:00", "Already at the end."))

    def test_the_name_of_a_song_comes_later(self):
        self.player.now = Now(200, 50, next=True, previous=True, name=("North Pier", "The Night Ferry"))
        self.player.names = [("North Pier", "The Night Ferry"), ("", ""), ("Salt and Static", "Low Tide Radio")]
        self.assertEqual(self.flick(1), ("Next song", "", "", "Next song."))
        self.assertTrue(wait_until(lambda: self.said() == ("Salt and Static", "Next song", "Low Tide Radio"), 2), self.said())

    def test_back_in_a_song(self):
        name = ("North Pier", "The Night Ferry")
        self.player.now, self.player.names = Now(200, 50, next=True, previous=True, name=name), [name]
        self.assertEqual(self.flick(-1), ("From the start", "", "North Pier, The Night Ferry", "From the start."))
        # The second one soon after goes to the song before, but the first song of all only starts again.
        self.assertEqual(self.flick(-1), ("Previous song", "", "", "Previous song."))
        self.assertTrue(wait_until(lambda: self.said()[0] == "From the start", 2))
        self.player.names = [("Salt and Static", "")]
        self.assertTrue(wait_until(lambda: self.said() == ("Salt and Static", "Previous song", ""), 2), self.said())

    def test_an_older_flick_is_dropped(self):
        self.player.now = Now(200, 50, next=True, previous=True, name=("North Pier", ""))
        self.player.names = [("Salt and Static", "")]
        self.flick(1)
        self.skips.clear()  # back to the ring
        count = len(self.page.orders)
        time.sleep(0.3)
        self.assertEqual((len(self.page.orders), self.skips.glass._shown), (count, {}))

    def test_says_that_nothing_can_skip(self):
        with self.assertRaises(LookupError):
            self.flick(1)
        self.assertEqual(self.said(), ("Nothing to skip", "", "Flick forward to go back to the ring."))
        self.assertEqual(self.skips.glass.stays, [skips.STAYS_QUIET])
        self.assertFalse(self.file.exists())

    def test_explains_itself_until_someone_has_skipped(self):
        self.skips.explain(SCREEN, False)
        time.sleep(0.1)
        self.assertEqual(self.page.orders, [])  # nothing plays
        self.player.now = Now(600, 300, seek=True)
        self.skips.explain(SCREEN, True)
        self.assertTrue(wait_until(lambda: "hint" in self.skips.glass._shown, 2))
        self.assertEqual({k: v for k, v in self.page.last("hint").items() if k != "scale"},
                         {"left": "Flick left: skip 10 s", "right": "Flick right: back 10 s", "light": True})
        self.flick(1)
        self.assertTrue(self.file.exists())
        self.page.orders.clear()
        for known in (self.skips, self.make()):  # also after the next start
            known.explain(SCREEN, False)
        time.sleep(0.1)
        self.assertEqual(self.page.orders, [])

    def test_a_page_that_draws_nothing(self):
        self.page.draw = lambda *_, **__: None
        self.player.now = Now(600, 300, seek=True)
        self.assertEqual(self.skips.skip(1, SCREEN, False), "10 s on.")
        self.assertEqual(self.skips.glass._shown, {})


class GlassCase(unittest.TestCase):
    PICTURE = 400, 336, bytes(400 * 336 * 4)

    def test_comes_from_the_side_of_the_flick(self):
        for way, edge in ((1, TV.x + TV.width), (-1, TV.x)):
            item = glass._Skip(TV, TV.height / 720, self.PICTURE, 1.5, way)
            x, _, width, _ = item.place()
            self.assertEqual(x + width if way > 0 else x, edge)
            (*_, first, _), _ = item.frame(item.came)[0]
            self.assertGreaterEqual(first * way, width)  # out of its own window, and so never on the next screen
            parts, alpha = item.frame(item.came + 0.5)
            self.assertEqual(({left for _, _, left, _ in parts}, len({down for *_, down in parts}), alpha), ({0}, 1, 255))

    def test_leaves_after_a_while(self):
        item = glass._Skip(SCREEN, 1, self.PICTURE, 1.5, 1)
        self.assertFalse(item.is_over(item.came + 1.6))
        self.assertTrue(item.is_over(item.came + 1.7))
        item.leave()
        self.assertTrue(item.is_over(time.monotonic() + glass.LEAVES + 0.01))

    def test_one_side_makes_room_for_the_other(self):
        shown = NotingGlass()
        shown.skip(SCREEN, 1, self.PICTURE, 1.5, 1)
        first = shown._shown[1]
        shown.skip(SCREEN, 1, self.PICTURE, 1.5, 1)
        self.assertIs(shown._shown[1], first)
        self.assertGreater(first.hit, first.came)
        shown.skip(SCREEN, 1, self.PICTURE, 1.5, -1)
        self.assertTrue(first.is_over(time.monotonic() + glass.LEAVES + 0.01))
        self.assertFalse(shown._shown[-1].is_over(time.monotonic() + 1))

    def test_real_windows_that_nobody_can_touch(self):
        """On a screen that isn't there, so nobody sees them."""
        made = []

        class Kept(glass._Window):
            def __init__(self):
                super().__init__()
                made.append(self.hwnd)

        away = dataclasses.replace(SCREEN, x=9000, y=0)
        before = glass.windows.in_front()
        with mock.patch.object(glass, "_Window", Kept):
            shown = glass.Glass()
            shown.hint(away, 1, (400, 52, bytes(400 * 52 * 4)), 5)
            shown.skip(away, 1, self.PICTURE, 0.2, 1)
            self.assertTrue(wait_until(lambda: len(made) == 2 and all(map(ctypes.windll.user32.IsWindowVisible, made)), 2))
            for hwnd in made:
                self.assertNotIn(hwnd, glass.windows.in_order())
            self.assertEqual(glass.windows.in_front(), before)
            shown.clear()
            self.assertTrue(wait_until(lambda: shown._thread is None and not any(map(ctypes.windll.user32.IsWindow, made)), 2))


if __name__ == "__main__":
    unittest.main()
