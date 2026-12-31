"""Tests the ring: what it shows, what flicks do to it, and the page in a real browser window."""

import ctypes
import dataclasses
import http.client
import json
import struct
import threading
import time
import unittest
from ctypes import wintypes
from unittest import mock

from tests.test_laptop import SCREEN, TOKEN, TV, ListenerCase

import adb
import listener
import page
import player
import ring
import settings
import windows
from displays import Display
from media import Now
from skips import Skips

FACTS = {"laptop": 84, "phone": 61, "wifi": "Home", "playing": "The Long Sail"}


def bmp(width=4, height=2):
    pixels = bytes(((width * 3 + 3) & ~3) * height)
    header = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 24, 0, len(pixels), 0, 0, 0, 0)
    return struct.pack("<2sIII", b"BM", 54 + len(pixels), 0, 54) + header + pixels


class FakePage:
    """Notes what the ring asks the page for, and has always finished it."""

    window = 99

    def __init__(self):
        self.orders, self.files, self.is_showing, self.answers, self.problem = [], {}, False, True, None
        self.on_key = self.on_gone = lambda *_: None
        self.starts = 0

    def start(self):
        if self.problem:
            raise page.PageError(self.problem)
        self.starts += 1

    def send(self, do, **more):
        self.orders.append((do, more))
        return len(self.orders)

    def done(self, number, timeout):
        """answers: whether it does, or one of these for each time that it is asked."""
        return self.answers.pop(0) if isinstance(self.answers, list) else self.answers

    def draw(self, do, timeout=1.0, **more):
        self.orders.append((do, more))
        return 4, 2, bytes(32)

    def cover(self, screen):
        self.is_showing, self.screen = True, screen

    def appear(self, seconds=0.0):
        self.orders.append(("(appear)", {}))

    def vanish(self, seconds=0.0):
        self.is_showing = False
        self.orders.append(("(vanish)", {}))

    def close_by_hand(self):
        was_showing, self.is_showing = self.is_showing, False
        self.on_gone(was_showing)

    def rect(self):
        s = self.screen
        return s.x, s.y, s.x + s.width, s.y + s.height

    def stop(self):
        self.is_showing = False

    def keep(self, name, data):
        self.files[name] = data
        return f"picture/{name}"

    def forget(self, but=()):
        self.files = {name: data for name, data in self.files.items() if name in but}

    def did(self, skip=("around",)):
        done, self.orders = [do for do, _ in self.orders if do not in skip], []
        return done

    def last(self, do):
        return next(more for name, more in reversed(self.orders) if name == do)


class FakeDesk:
    """A desktop with windows that are only names."""

    def __init__(self, *names):
        self.open = {i + 1: name for i, name in enumerate(names)}
        self.front, self.large, self.looks = 1, [], []
        self.admin = set()  # windows that Windows keeps out of reach
        desk = self

        class Large:
            def __init__(self, hwnd, screen):
                self.refused = hwnd in desk.admin
                desk.large.append(hwnd)
                desk.screen = screen

            def put_back(self):
                desk.large.append("back")

        self.Large = Large

    def in_order(self, skip=()):
        return [hwnd for hwnd in self.open if hwnd not in skip]

    def look_at(self, hwnds, largest, card):
        self.looks.append(list(hwnds))
        return [windows.Window(h, self.open[h], "Program", self.open[h] == "Asleep",
                               None if self.open[h] == "Asleep" else bmp(), bmp(), b"\x89PNG icon") for h in hwnds]

    def exists(self, hwnd):
        return hwnd in self.open

    def in_front(self):
        return self.front

    def title_and_program(self, hwnd):
        return self.open.get(hwnd, ""), "program"

    def activate(self, hwnd):
        self.front = hwnd


class FakePlayer:
    """What plays on the laptop. now: what the next flicks find, or None for silence."""

    def __init__(self, now=None):
        self.now, self.asked, self.names = now, [], [("", "")]

    def skip(self, way, title="", program=""):
        self.asked.append((way, title, program))
        if self.now and self.now.kind == "film":
            goal = max(0, min(self.now.length, self.now.at + 10 * way))
            self.now = dataclasses.replace(self.now, moved=round(goal - self.now.at), at=goal)
        return self.now

    def look(self, title="", program=""):
        return self.now

    def name(self):
        """The first of the names, until only one is left."""
        return self.names.pop(0) if len(self.names) > 1 else self.names[0]


class FakeGlass:
    def __init__(self):
        self.shown = []

    def skip(self, screen, scale, picture, stays, way):
        self.shown.append(way)
        self.screen = screen

    def hint(self, screen, scale, picture, stays):
        self.shown.append("hint")

    def clear(self):
        self.shown = []


class FakeAround:
    last = {name: None for name in FACTS}

    def look(self, slowly):
        self.last = FACTS
        yield FACTS


def make_ring(*names):
    page, desk = FakePage(), FakeDesk(*names)
    return ring.Ring(page, desk, FakeAround(), skips=Skips(page, desk, FakePlayer(), FakeGlass()))


class RingCase(unittest.TestCase):
    def setUp(self):
        for name in ("SETTLE_SECONDS", "OPENING_SECONDS"):
            patch = mock.patch.object(ring, name, 0)
            patch.start()
            self.addCleanup(patch.stop)
        self.ring = make_ring("Mail", "Asleep", "Notes")
        self.page, self.desk = self.ring.page, self.ring.desk
        self.addCleanup(lambda: setattr(self.ring, "mode", "off"))

    def names(self):
        return [card.name for card in self.ring.cards]

    def test_shows_everything_that_is_open(self):
        self.ring.open(SCREEN)
        self.assertEqual(self.names(), ["Your phone", "Mail", "Asleep", "Notes", "Close"])
        cards = self.page.last("open")["cards"]
        self.assertEqual([c["kind"] for c in cards], ["phone", "window", "window", "window", "close"])
        self.assertEqual(cards[1]["shape"], (4, 2))
        self.assertTrue(cards[1]["large"] != cards[1]["picture"] and cards[1]["large"].startswith("picture/"))
        self.assertNotIn("large", cards[2])
        self.assertEqual(cards[2]["about"], "Program, minimised")
        json.dumps(cards)
        self.assertEqual(self.page.did(), ["open", "start", "(appear)"])

    def test_is_as_light_as_the_app_says(self):
        self.ring.open(SCREEN)
        self.assertIs(self.page.last("open")["light"], False)
        self.ring.is_light = lambda: True  # chosen while the ring is open
        self.ring.turn(1)
        self.ring.show_window()
        self.ring.come_back()
        self.assertIs(self.page.last("prepare")["light"], True)
        self.ring.close()
        self.ring.open(SCREEN)
        self.assertIs(self.page.last("open")["light"], True)

    def test_shows_less_if_the_app_says_so(self):
        self.ring.open(SCREEN, windows=False, facts=False)
        self.assertEqual(self.names(), ["Your phone", "Close"])
        self.assertEqual(self.desk.looks, [[]])  # no pictures of windows either
        self.ring.zoom_in()
        self.ring.step_aside()
        self.ring.come_back()
        self.assertEqual(self.names(), ["Your phone", "Close"])
        self.assertEqual({str(more) for do, more in self.page.orders if do == "around"}, {"{'clock': False}"})
        self.ring.close()
        self.ring.open(SCREEN)
        self.assertEqual(len(self.names()), 5)
        self.assertNotIn("clock", self.page.last("around"))

    def test_the_whole_opening_plays_only_after_a_while(self):
        seen = []
        for ago in (None, 5, ring.LONG_AGO + 5):
            if ago:
                self.ring._closed_at = time.monotonic() - ago
            self.ring.open(SCREEN)
            seen.append(self.page.last("start")["full"])
            self.ring.close()
        self.assertEqual(seen, [True, False, True])

    def test_turns_around_and_around(self):
        self.ring.open(SCREEN)
        seen = [self.ring.turn(by).name for by in (1, 1, 1, 1, 1, -1, -1, -3)]
        self.assertEqual(seen, ["Mail", "Asleep", "Notes", "Close", "Your phone", "Close", "Notes", "Your phone"])
        self.assertEqual(self.page.last("turn")["at"], 0)

    def test_opens_a_window_and_puts_it_back(self):
        self.ring.open(SCREEN)
        self.ring.turn(3)
        self.page.did()
        self.ring.show_window()
        self.assertEqual((self.ring.mode, self.desk.front, self.desk.large), ("item", 3, [3]))
        self.assertEqual(self.page.did(), ["enter", "(vanish)"])
        self.assertIsNone(self.ring.rect())
        self.ring.come_back()
        self.assertEqual((self.ring.mode, self.ring.front.name, self.desk.large), ("ring", "Notes", [3, "back"]))
        self.assertEqual(self.page.did(), ["prepare", "(appear)", "back"])
        self.assertEqual(self.desk.looks[-2:], [[3], []])  # only this one can look different now

    def test_windows_come_and_go_while_one_is_open(self):
        self.ring.open(SCREEN)
        self.ring.turn(3)
        self.ring.show_window()
        del self.desk.open[1]
        self.desk.open[7] = "New"
        self.ring.come_back()
        self.assertEqual(self.names(), ["Your phone", "Asleep", "Notes", "New", "Close"])
        self.assertEqual(self.ring.front.name, "Notes")
        self.ring.show_window()
        del self.desk.open[3]
        self.ring.come_back()
        self.assertEqual(self.names(), ["Your phone", "Asleep", "New", "Close"])
        self.assertEqual(self.ring.front.name, "New")
        # Only pictures of cards that are still there are kept: two of one window, one icon each.
        self.assertEqual(len(self.page.files), 5)

    def test_the_mirror_gets_no_card_of_its_own(self):
        self.ring.open(SCREEN)
        self.ring.zoom_in(waiting=True)
        self.ring.step_aside()
        self.desk.open[42] = "flickCast mirror"
        self.ring.mirror = lambda: 42
        self.ring.come_back()
        self.assertEqual(self.names(), ["Your phone", "Mail", "Asleep", "Notes", "Close"])

    def test_a_window_that_is_gone_is_explained(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        del self.desk.open[1]
        with self.assertRaises(LookupError):
            self.ring.show_window()
        self.assertEqual((self.ring.mode, self.ring.front.name), ("ring", "Asleep"))
        self.assertIn("closed", self.page.last("back")["problem"])
        self.assertEqual(self.desk.large, [])

    def test_closing_gives_the_desktop_back(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        self.ring.show_window()
        self.ring.come_back()
        self.desk.front = 99
        self.ring.close()
        self.assertEqual((self.ring.mode, self.desk.front, self.page.files, self.page.is_showing), ("off", 1, {}, False))
        self.page.did()
        self.ring.close()
        self.assertEqual(self.page.did(), [])

    def test_closing_its_window_by_hand_ends_it(self):
        ended = []
        self.ring.on_end = lambda: ended.append(1)
        self.page.close_by_hand()
        self.assertEqual(ended, [])
        self.ring.open(SCREEN)
        self.page.close_by_hand()
        self.assertEqual((self.ring.mode, ended, self.page.files), ("off", [1], {}))
        self.assertEqual(self.page.did()[-1], "forget")

    def test_what_was_chosen_stays_when_the_page_behind_it_crashes(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        self.ring.show_window()
        self.page.close_by_hand()
        self.assertEqual((self.ring.mode, self.desk.large), ("item", [1]))
        self.ring.come_back()
        self.assertEqual((self.ring.mode, self.page.is_showing, self.desk.large), ("ring", True, [1, "back"]))

    def test_does_not_come_back_after_it_was_closed(self):
        self.ring.open(SCREEN)
        self.ring.zoom_in(waiting=True)
        self.page.close_by_hand()
        self.ring.come_back("The phone did not answer.")
        self.assertEqual((self.ring.mode, self.page.is_showing), ("off", False))

    def test_nothing_stays_on_the_screen_if_opening_fails(self):
        with mock.patch.object(self.ring, "_window_cards", side_effect=MemoryError), self.assertRaises(MemoryError):
            self.ring.open(SCREEN)
        self.assertEqual((self.ring.mode, self.page.is_showing, self.page.files), ("off", False, {}))
        self.ring.open(SCREEN)
        self.assertEqual((self.ring.mode, self.page.is_showing), ("ring", True))

    def test_a_page_that_crashed_gets_a_second_chance(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        self.ring.show_window()
        self.page.starts, self.page.answers = 0, [False, True, True]
        self.ring.come_back()
        self.assertEqual((self.ring.mode, self.page.starts), ("ring", 2))
        self.assertEqual(self.page.last("around"), FACTS)
        self.page.answers = True
        self.ring.show_window()
        self.page.answers = False
        with self.assertRaises(page.PageError):
            self.ring.come_back()
        self.assertFalse(self.page.is_showing)

    def test_a_program_that_runs_as_administrator(self):
        self.ring.open(SCREEN)
        self.ring.turn(3)
        self.desk.admin.add(3)
        with self.assertRaisesRegex(LookupError, "administrator"):
            self.ring.show_window()
        self.assertEqual((self.ring.mode, self.page.is_showing), ("ring", True))
        self.assertIn("administrator", self.page.last("back")["problem"])
        self.ring.turn(-1)
        self.ring.show_window()
        self.assertEqual(self.desk.large, [3, 2])

    def test_the_ring_gets_the_keyboard_back(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        self.ring.show_window()
        self.ring.come_back()
        self.assertEqual(self.desk.front, self.page.window)

    def test_keeps_no_pictures_of_private_windows(self):
        self.ring.open(SCREEN)
        self.ring.turn(1)
        self.ring.show_window()
        self.ring.close()
        self.assertEqual(self.page.did()[-1], "forget")
        self.assertEqual(self.page.files, {})
        for card in self.ring.cards[1:-1]:
            self.assertEqual((card.window.picture, card.window.small, card.window.icon), (None, None, None))

    def test_a_page_that_does_not_answer(self):
        self.page.answers = False
        with self.assertRaises(page.PageError):
            self.ring.open(SCREEN)
        self.assertEqual((self.ring.is_open, self.page.is_showing, self.page.files), (False, False, {}))

    def test_the_phone_gets_its_picture(self):
        self.ring.show_phone(bmp())
        self.assertEqual(self.page.did(), [])
        self.ring.open(SCREEN)
        self.ring.show_phone(None)
        self.ring.show_phone(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 1080, 2400))
        self.assertEqual(self.page.last("picture")["shape"], (1080, 2400))
        self.ring.turn(1)
        self.ring.show_window()
        self.ring.come_back()
        self.assertIn("picture", self.page.last("prepare")["cards"][0])

    def test_keeps_the_facts_around_it_right(self):
        self.ring.open(SCREEN)
        time.sleep(0.3)
        self.assertEqual(self.page.last("around"), FACTS)

    def test_a_window_returns_to_a_screen_that_is_there(self):
        rect = wintypes.RECT
        near = windows._monitor(windows._MonitorFromRect(ctypes.byref(rect(0, 0, 9, 9)), 2))
        self.assertEqual(windows._on_a_screen(rect(-8, 0, 300, 200), near), (-8, 0, 308, 200))
        gone = rect(near.right, 0, near.right + 1920, 1080)
        for left in (near.right - 8, near.right + 900):  # it stood on the screen that was unplugged
            place = windows._on_a_screen(rect(left, 50, left + 300, 250), rect(90000, 0, 91920, 1080))
            self.assertEqual(place[2:], (300, 200))
            at = windows._monitor(windows._MonitorFromRect(ctypes.byref(rect(left, 50, left + 300, 250)), 2))
            self.assertTrue(at.left <= place[0] and place[0] + 300 <= at.right, place)
            self.assertNotEqual(bytes(at), bytes(gone))

    def test_what_a_card_says_about_its_window(self):
        for app, minimised, about in (("iTunes", False, "iTunes"), ("eM Client", True, "eM Client, minimised"),
                                      ("", True, "Minimised"), ("", False, "Window")):
            card = ring.Card("window-1", "window", "Title")
            self.ring._look(card, windows.Window(1, "Title", app, minimised))
            self.assertEqual(card.about, about)

    def test_short_titles(self):
        for title, app, short in (
            ("Notes - Microsoft Word", "Microsoft Word", "Notes"),
            ("main.py - flickCast - Visual Studio Code", "Visual Studio Code", "main.py - flickCast"),
            ("a - b \u2014 Mozilla Firefox", "Firefox", "a - b"),
            ("Fix - the bug", "Some Editor", "Fix - the bug"),
            ("Calculator", "Calculator", "Calculator"),
        ):
            self.assertEqual(windows.short_title(title, app), short)


class RingFlickCase(ListenerCase):
    """The same requests that the phone sends, with the ring in between."""

    def setUp(self):
        for module, name, value in ((ring, "SETTLE_SECONDS", 0), (ring, "OPENING_SECONDS", 0), (listener, "RING_PAUSE", 0.0)):
            patch = mock.patch.object(module, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def build_ring(self, *args, names=("Mail", "Notes"), **more):
        self.ring = make_ring(*names)
        self.build(*args, ring=self.ring, **more)
        self.addCleanup(lambda: setattr(self.ring, "mode", "off"))

    def flick(self, path="/toggle"):
        status, body = self.call(path)
        return status, body["state"], body["message"]

    def test_choose_the_phone_and_come_back(self):
        self.build_ring()
        self.assertEqual(self.flick()[:2], (200, "playing"))
        self.assertFalse(self.player.is_running())
        self.assertEqual(self.call("/status", "GET")[1]["ring"], "open")
        self.assertNotIn("phone", self.call("/status", "GET")[1])
        self.assertEqual(self.flick()[:2], (200, "playing"))
        self.assertTrue(self.player.is_running())
        self.assertEqual((self.ring.mode, self.ring.page.is_showing), ("item", False))
        self.assertIs(self.call("/status", "GET")[1]["phone"], True)
        self.assertEqual(self.flick("/next"), (409, "playing", "Flick forward first, to go back to the ring."))
        self.assertEqual(self.flick(), (200, "playing", "Back to the ring."))
        self.assertFalse(self.player.is_running())
        self.assertEqual(self.flick("/previous"), (200, "playing", "Previous card."))
        self.assertEqual(self.flick(), (200, "stopped", "Closed."))
        self.assertEqual(self.windows.moves, [])  # the Alt+Tab list has no part in this

    def test_the_phone_stands_on_the_colour_of_the_ring(self):
        for light in (False, True):
            self.build_ring()
            self.ring.is_light = lambda: light
            self.flick()
            self.flick()
            self.assertEqual("--background-color=FFF" in json.loads(self.args_file.read_text())["args"], light)
            self.call("/stop")

    def test_choose_a_window(self):
        self.build_ring()
        self.flick("/start")
        self.assertEqual(self.flick("/start")[2], "Already showing.")
        self.assertEqual([self.flick("/next")[2] for _ in range(2)], ["Next card."] * 2)
        self.assertEqual(self.flick(), (200, "playing", "Opened Program."))
        self.assertEqual((self.ring.desk.large, self.call("/status", "GET")[1]["state"]), ([2], "playing"))
        self.assertEqual(self.call("/status", "GET")[1]["ring"], "open")  # or the app would send no flicks to a side
        self.assertEqual(self.flick("/stop"), (200, "stopped", "Stopped."))
        self.assertEqual((self.ring.desk.large, self.ring.mode), ([2, "back"], "off"))
        self.assertEqual(self.flick("/stop")[2], "Already stopped.")

    def test_skip_in_what_plays_while_a_window_is_open(self):
        self.build_ring()
        player = self.ring.skips.player
        self.flick()
        self.flick("/next")
        self.assertEqual(self.flick(), (200, "playing", "Opened Program."))
        self.assertEqual(self.flick("/next"), (409, "playing", "Nothing to skip here."))
        player.now = Now(600, 575, seek=True)
        self.assertEqual([self.flick(path)[2] for path in ("/next", "/next", "/next", "/previous")],
                         ["10 s on.", "10 s on.", "5 s on.", "10 s back."])
        player.now = Now(600, 0, seek=True)
        self.assertEqual(self.flick("/previous"), (200, "playing", "Already at the start."))
        player.now = Now(200, 50, seek=True, next=True, previous=True)
        self.assertEqual([self.flick(path)[2] for path in ("/next", "/previous", "/previous")],
                         ["Next song.", "From the start.", "Previous song."])
        self.assertEqual(player.asked[0], (1, "Mail", "program"))
        asked = len(player.asked)
        self.assertEqual(self.flick()[2], "Back to the ring.")
        self.assertEqual(self.flick("/next")[2], "Next card.")
        self.assertEqual(len(player.asked), asked)

    def test_a_window_that_is_gone(self):
        self.build_ring()
        self.flick()
        self.flick("/next")
        self.ring.desk.open.clear()
        self.assertEqual(self.flick(), (409, "playing", "That window has been closed."))
        self.assertEqual([c.kind for c in self.ring.cards], ["phone", "close"])

    def test_windows_can_be_chosen_without_adb(self):
        self.build_ring({"connected": False, "listening": False})
        self.assertEqual(self.flick()[:2], (200, "playing"))
        status, state, message = self.flick()
        self.assertEqual((status, state, self.ring.mode), (502, "playing", "ring"))
        self.assertEqual(self.ring.page.last("back")["problem"], message)
        self.flick("/next")
        self.assertEqual(self.flick()[2], "Opened Program.")

    def test_the_phone_is_shown_right_away_without_a_ring(self):
        self.build_ring()
        self.ring.page.problem = "No Edge."
        self.assertEqual(self.flick()[:2], (200, "playing"))
        self.assertTrue(self.player.is_running())
        self.assertEqual(self.call("/check", "GET")[0], 200)
        self.assertEqual(self.flick("/next")[2], "Next window.")
        self.assertEqual(self.flick()[1], "stopped")

    def test_the_app_says_what_a_flick_opens(self):
        self.build_ring()
        self.assertEqual(self.flick("/toggle?opens=phone")[:2], (200, "playing"))
        self.assertTrue(self.player.is_running())
        self.assertNotIn("ring", self.call("/status", "GET")[1])
        self.assertEqual(self.flick("/next")[2], "Next window.")
        self.assertEqual(self.flick("/toggle?opens=phone")[1:], ("stopped", "Stopped."))
        self.assertEqual(self.flick("/start?windows=no&facts=no")[:2], (200, "playing"))
        self.assertEqual([c.kind for c in self.ring.cards], ["phone", "close"])
        self.assertEqual(self.flick("/toggle?opens=phone")[:2], (200, "playing"))  # opens the card in front
        self.assertEqual((self.ring.mode, self.player.is_running()), ("item", True))
        self.flick("/stop")
        self.flick("/start?facts=no&something=else")
        self.assertEqual(len(self.ring.cards), 4)
        self.assertEqual(self.ring.page.last("around"), {"clock": False})

    def test_a_flick_right_after_a_stop_is_not_refused(self):
        self.build_ring()
        self.flick()
        self.flick("/stop")
        with self.caster._lock:  # a flick has it, or wants it at this moment
            look = threading.Thread(target=self.caster._leave_the_ring, args=(self.caster._session,), daemon=True)
            look.start()
            look.join(3)
            self.assertFalse(look.is_alive())

    def test_the_waiting_window_is_opened_again(self):
        self.build_ring()
        self.ring.page.problem = "No Edge."
        with self.assertLogs("flickcast", "WARNING") as logs:
            self.caster.adb.refresh = lambda: True  # the fake one takes its time
            threading.Thread(target=self.caster.keep_connected, args=(0.05,), daemon=True).start()
            time.sleep(1)
        self.assertEqual(len([line for line in logs.output if "No Edge" in line]), 1)
        self.ring.page.problem, self.ring.page.starts = None, 0
        time.sleep(0.5)
        self.assertGreater(self.ring.page.starts, 0)

    def test_a_dark_phone_opens_nothing(self):
        self.build_ring({"wake": "Asleep"})
        self.assertEqual(self.flick()[:2], (409, "stopped"))
        self.assertNotIn("(appear)", self.ring.page.did())
        self.assertEqual((self.ring.page.is_showing, self.ring.page.files), (False, {}))

    def test_a_phone_that_can_not_be_started_leads_back(self):
        self.build_ring(screen="laptop")
        self.flick()
        self.player.command = ["C:/not/there/scrcpy.exe"]
        status, body = self.call()
        state, message = body["state"], body["message"]
        self.assertIs(body["phone"], False)
        self.assertEqual((status, state, self.ring.mode), (502, "playing", "ring"))
        self.assertIn("could not start", message)
        self.assertEqual(self.ring.page.last("back")["problem"], message)

    def test_a_flick_ends_the_mirror_even_if_the_ring_does_not_come_back(self):
        self.build_ring()
        self.flick()
        self.flick()
        self.assertTrue(self.player.is_running())
        self.ring.page.problem = "No Edge."
        self.assertEqual(self.flick(), (502, "stopped", "No Edge."))
        self.assertFalse(self.player.is_running())
        self.assertEqual(self.ring.mode, "off")

    def test_the_ring_follows_the_tv_when_the_lid_is_closed(self):
        self.build_ring()
        self.flick()
        self.flick("/next")
        self.flick()
        self.assertEqual(self.ring.desk.screen.x, TV.x)
        self.monitors = [dataclasses.replace(TV, x=0, y=0)]
        self.flick("/next")  # also with what this one shows over the window
        self.assertEqual(self.ring.skips.glass.screen.x, 0)
        self.flick()
        self.assertEqual((self.ring.mode, self.ring.page.screen.x), ("ring", 0))

    def test_a_mirror_that_ends_by_itself_ends_the_ring(self):
        self.build_ring()
        self.caster.screen_check_seconds = 60
        self.flick()
        self.flick()
        self.player.stop()
        self.assertEqual(self.call("/status", "GET")[1]["state"], "stopped")
        self.assertEqual(self.flick()[:2], (200, "playing"))
        self.assertEqual((self.ring.mode, self.ring.front.kind), ("ring", "phone"))

    def test_a_mirror_that_ends_by_itself_leaves_no_pictures(self):
        self.build_ring()
        self.flick()
        self.flick()
        self.assertTrue(self.ring.page.files)
        self.player.stop()
        time.sleep(1)
        self.assertEqual((self.ring.mode, self.ring.page.files), ("off", {}))

    def test_the_ring_closes_when_the_tv_goes_away(self):
        for steps in ((), ("/next", "/toggle")):
            with self.subTest(steps=steps):
                self.build_ring()
                self.flick()
                for step in steps:
                    self.flick(step)
                time.sleep(0.7)
                self.assertTrue(self.ring.is_open)
                self.monitors = [SCREEN]
                time.sleep(1.2)
                self.assertFalse(self.ring.is_open)

    def test_pauses_between_flicks(self):
        self.build_ring(cooldown=60.0)
        self.assertEqual(self.flick()[0], 200)
        self.flick("/previous")
        self.assertEqual(self.flick()[2], "Closed.")
        self.assertEqual(self.flick()[:2], (429, "stopped"))

    def test_the_opening_can_be_skipped(self):
        self.build_ring()
        with mock.patch.object(ring, "OPENING_SECONDS", 60):
            self.flick()
            self.assertEqual(self.flick()[2], "Skipped the opening screen.")
            self.flick()
        self.assertEqual(self.ring.mode, "item")

    def test_keys_on_the_laptop(self):
        self.build_ring({"wake": "Asleep"}, screen="laptop")
        with self.assertLogs("flickcast", "INFO"), mock.patch.object(player, "bring_to_front"):
            self.caster.require_screen_on = False
            key = self.caster.on_key
            key({"do": "turn", "by": 1})
            self.assertEqual(self.ring.mode, "off")
            self.flick()
            self.caster.require_screen_on = True  # the keys must work although the phone is dark
            key({"do": "turn", "by": 500})
            self.assertEqual(self.ring.at, 20)
            key({"do": "turn", "by": 1})
            key({"do": "forward"})
            self.assertEqual((self.ring.mode, self.ring.front.name), ("item", "Mail"))
            key({"do": "forward"})
            key({"do": "nonsense"})
            self.assertEqual(self.ring.mode, "ring")
            key({"do": "close"})
            self.assertEqual(self.ring.mode, "off")

    def test_what_a_flick_opens_is_a_setting(self):
        text = settings.EXAMPLE_CONFIG.read_text("utf8").replace("CHANGE_ME", TOKEN).replace("port = 8765", "port = 0")
        for value, kind in (("ring", ring.Ring), ("", ring.Ring), ("Phone", type(None))):
            self.build()
            path = self.dir / "config.ini"
            path.write_text(text.replace("flick_opens = ring", f"flick_opens = {value}"), "utf8")
            with mock.patch.object(listener, "find_program", lambda *_: "program"):
                server = listener.make_server(listener.load(path), local_test=True)
            server.server_close()
            self.assertIsInstance(server.caster.ring, kind)
        path.write_text(text.replace("flick_opens = ring", "flick_opens = tv"), "utf8")
        with mock.patch.object(listener, "find_program", lambda *_: "program"), \
                self.assertRaisesRegex(settings.ConfigError, "ring or phone"):
            listener.make_server(listener.load(path), local_test=True)


class PhoneFactsCase(unittest.TestCase):
    def test_battery_and_picture(self):
        phone = adb.Adb(["adb"], "192.0.2.50")
        for output, level in ((b"  level: 61\r\n", 61), (b"", None), (b"error: device offline", None)):
            with mock.patch.object(phone, "_run", lambda *_, **__: (0, output)):
                self.assertEqual(phone.battery(), level)
        for code, output, found in ((0, b"\x89PNG...", True), (0, b"error", False), (None, b"\x89PNG.", False)):
            with mock.patch.object(phone, "_run", lambda *_, **__: (code, output)):
                self.assertEqual(phone.picture() is not None, found)


class PageCase(unittest.TestCase):
    """The real page in the real browser, on a screen that isn't there, so nobody sees it."""

    FAR = Display(0, "Far away", "test", True, False, False, 9000, 0, 1280, 720)

    @classmethod
    def setUpClass(cls):
        try:
            page.find_edge()
        except page.PageError as err:
            raise unittest.SkipTest(str(err))

    def setUp(self):
        patch = mock.patch.object(page, "activate")  # or it would take the keyboard away
        patch.start()
        self.addCleanup(patch.stop)
        self.dir = self.enterContext(__import__("tempfile").TemporaryDirectory(ignore_cleanup_errors=True))
        self.keys = []
        self.page = page.Page(self.keys.append, profile=self.dir)
        self.addCleanup(self.end)

    def end(self):
        self.page.stop()
        for proc in self.page._ending.values():  # they still use the folder
            proc.wait(20)

    def get(self, path, host=None):
        server = self.page._server
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        conn.request("GET", path, headers={"Host": host or server.host})
        reply = conn.getresponse()
        return reply.status, reply.read()

    def test_from_opening_to_closing(self):
        desk = FakeDesk("Mail", "Notes")
        with mock.patch.object(ring, "SETTLE_SECONDS", 0):
            shown = ring.Ring(self.page, desk, FakeAround())
            answers = []
            wait = self.page.done
            self.page.done = lambda number, timeout: answers.append(wait(number, timeout)) or answers[-1]
            shown.open(self.FAR)
            self.assertEqual(self.page.rect(), (9000, 0, 10280, 720))
            shown.hurry()
            shown.turn(2)
            shown.show_window()
            self.assertIsNone(shown.rect())
            shown.come_back()
            shown.turn(-2)
            shown.zoom_in(waiting=True)
            shown.come_back("It did not work.")
            shown.turn(-1)
            self.assertEqual(shown.front.kind, "close")
            shown.close()
        # The page has finished everything in time that the laptop waited for.
        self.assertEqual(answers, [True] * 6)

        secret = self.page._server.url.split("/")[3]
        for name, (file, _) in page.FILES.items():
            self.assertEqual(self.get(f"/{secret}/{name}"), (200, (page.FOLDER / file).read_bytes()))
        self.page.keep("1", bmp())
        self.assertEqual(self.get(f"/{secret}/picture/1")[0], 200)
        self.assertEqual(self.get("/picture/1")[0], 404)
        self.assertEqual(self.get(f"/{secret}/picture/1", host="example.com")[0], 404)
        self.assertEqual(self.get(f"/{secret}/picture/2")[0], 404)
        self.assertEqual(self.get(f"/{secret}/../listener.py")[0], 404)
        self.page.forget()
        self.assertEqual(self.get(f"/{secret}/picture/1")[0], 404)

        gone = threading.Event()
        self.page.on_gone = lambda was_showing: was_showing or gone.set()
        self.page._proc.kill()
        self.assertTrue(gone.wait(5))
        self.assertFalse(self.page.ready)

    def test_draws_what_a_flick_to_a_side_shows(self):
        self.page.start()
        about = {"way": 1, "first": "1:12:50", "second": "of 2:03:00", "part": 0.5, "quiet": False, "light": False, "scale": 1}
        width, height, dots = self.page.draw("skip", 10, words="+10 s", **about)  # its window is out of sight
        self.assertEqual((width, height, len(dots)), (440, 336, 440 * 336 * 4))
        dot = lambda x, y: dots[4 * (y * width + x):4 * (y * width + x) + 4]
        self.assertEqual((dot(0, 0), dot(200, 10), dot(439, 10)), (bytes(4), b"\0\0\0\xff", bytes(4)))  # the left half
        self.assertEqual((dot(200, 178), dot(439, 178)), (bytes(4), b"\0\0\0\xff"))  # the right half, below it
        self.assertEqual(dot(100, 165), b"\xff\xe4\x9b\xff")  # how far the film has come, in the laptop's blue
        long, _, _ = self.page.draw("skip", 10, **{**about, "words": "A name that is much too long " * 5, "part": None})
        self.assertLessEqual(long, 940)
        self.assertEqual(self.page.draw("hint", 10, left="Left", right="Right", light=True, scale=2)[1], 104)
        self.page.stop()
        self.assertIsNone(self.page.draw("hint", 10, left="", right="", light=True, scale=1))

    def test_a_window_that_someone_minimises_or_closes(self):
        with mock.patch.object(ring, "SETTLE_SECONDS", 0):
            shown = ring.Ring(self.page, FakeDesk("Mail"), FakeAround())
            ended = threading.Event()
            shown.on_end = ended.set
            for how in (0xF020, 0xF060):  # what Win+D and Alt+F4 send
                shown.open(self.FAR)
                ctypes.windll.user32.PostMessageW(self.page.window, 0x112, how, 0)
                self.assertTrue(ended.wait(4), hex(how))
                self.assertEqual((shown.mode, self.page.is_showing), ("off", False))
                ended.clear()
                shown.open(self.FAR)  # and the ring opens again as if nothing had been
                self.assertEqual(self.page.rect(), (9000, 0, 10280, 720))
                shown.close()

    def look(self):
        """What someone at the laptop would notice of the window: on a screen, or in the taskbar and Alt+Tab."""
        user32, alpha, found = ctypes.windll.user32, ctypes.c_ubyte(255), set()
        proc = self.page._proc
        window = user32.FindWindowExW(None, None, page.WINDOW_CLASS, None)
        while proc and window:
            if page.process_of(window) == proc.pid and user32.IsWindowVisible(window):
                small = user32.IsIconic(window)  # first, because it is made see-through before it is restored
                style = user32.GetWindowLongW(window, page.GWL_EXSTYLE)
                user32.GetLayeredWindowAttributes(window, None, ctypes.byref(alpha), None)
                clear = style & page.WS_EX_LAYERED and not alpha.value
                if not clear and not small:
                    found.add("screen")
                if not style & page.WS_EX_TOOLWINDOW:
                    found.add("taskbar")
            window = user32.FindWindowExW(None, window, page.WINDOW_CLASS, None)
        return found

    def test_nobody_notices_the_window_before_it_is_needed(self):
        noticed, ready = set(), threading.Event()

        def watch():
            while not ready.wait(0.005):
                noticed.update(self.look())

        watching = threading.Thread(target=watch)
        watching.start()
        try:
            self.page.start()
        finally:
            ready.set()
            watching.join()
        self.assertNotIn("screen", noticed)
        for _ in range(2):  # new, and after it was used
            self.assertFalse(ctypes.windll.user32.IsWindowVisible(self.page.window))
            ctypes.windll.user32.ShowWindow(self.page.window, page.SW_SHOWNOACTIVATE)  # as Windows may do
            self.assertEqual(self.look(), set())
            self.page.cover(self.FAR)
            self.page.appear()
            self.assertEqual(self.look(), {"screen", "taskbar"})
            self.page.vanish()

    def test_f5_does_not_load_the_page_again(self):
        self.page.start()
        orders = self.page._orders
        self.page.cover(self.FAR)
        inside = ctypes.windll.user32.FindWindowExW(self.page.window, None, "Chrome_RenderWidgetHostHWND", None)
        for message in (0x100, 0x101):
            ctypes.windll.user32.PostMessageW(inside or self.page.window, message, 0x74, 0)
        time.sleep(1.5)
        self.assertIs(self.page._orders, orders)
        # Even a page without cards goes on afterwards.
        self.page.send("turn", at=1)
        number = self.page.send("open", cards=[{"id": "phone", "kind": "phone", "name": "Phone", "about": ""}], at=0)
        self.assertTrue(self.page.done(number, 3))
        self.page.send("start", full=False)
        self.assertTrue(self.page.done(self.page.send("enter"), 3))


if __name__ == "__main__":
    unittest.main()
