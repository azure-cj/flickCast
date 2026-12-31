"""Tests flicks to a side while a window fills the screen: what they skip, and what they show."""

import time
import unittest
from contextlib import contextmanager
from unittest import mock

from tests.test_laptop import SCREEN  # noqa: F401 (this also finds the laptop's modules)

import media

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
            self.assertEqual(self.flick(way, player, SONG).kind, "song")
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

    def test_nothing_plays_or_nothing_answers(self):
        self.assertIsNone(self.flick(1, None))
        self.assertIsNone(self.flick(1, FakePlayer(does=0)))
        with mock.patch.object(media, "_current", side_effect=OSError("gone")):
            self.assertEqual((media.skip(1), media.look(), media.name(), media.playing()), (None, None, ("", ""), None))


if __name__ == "__main__":
    unittest.main()
