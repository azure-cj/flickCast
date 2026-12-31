"""The ring: every open window and the phone on one screen, to choose from with flicks."""

import logging
import struct
import threading
import time
from dataclasses import dataclass, field

import around
import media
import windows
from page import Page, PageError
from skips import Skips

log = logging.getLogger("flickcast.ring")

OPENING_SECONDS = 2.1  # how long ring.js shows the opening screen before the ring unfolds
CARD = (630, 354)  # the size of a window's card in ring.js, on a stage of 1280 x 720
LONG_AGO = 1800  # after this many seconds the whole opening plays again
AROUND_SECONDS = 5  # how often to look at what is playing, and
SLOW_SECONDS = 60  # at the batteries and the Wi-Fi
FADE_IN, FADE_OUT, CROSS_FADE = 0.3, 0.4, 0.14
NO_ANSWER = "The ring's window did not answer."
ANSWER_SECONDS = 8  # it needs one, but several if the window is new and a game keeps the laptop busy
SETTLE_SECONDS = 0.15  # a window needs this to draw itself in its new size


@dataclass
class Card:
    id: str
    kind: str  # phone, window or close
    name: str
    about: str = ""
    window: windows.Window | None = field(default=None, repr=False)
    looks: dict = field(default_factory=dict)  # what only the page needs

    def for_page(self):
        return {"id": self.id, "kind": self.kind, "name": self.name, "about": self.about, **self.looks}


def shape(picture):
    """Width and height, from the head of a BMP or PNG file."""
    if picture.startswith(b"BM"):
        width, height = struct.unpack_from("<ii", picture, 18)
        return width, abs(height)
    return struct.unpack_from(">II", picture, 16)


class Ring:
    """What the ring shows, and which card is in front. The page only draws it."""

    def __init__(self, page=None, desk=windows, look_around=None, is_light=lambda: False, skips=None):
        self.page = page or Page()
        self.page.on_gone = self._window_closed
        self.desk = desk
        self.look_around = look_around or Around()
        self.skips = skips or Skips(self.page, desk)
        self.is_light = is_light  # asked each time that the cards are drawn
        self.light = False  # how it looks now
        self.mode = "off"  # or ring: choosing, item: one thing fills the screen
        self.at = 0  # counts on past the last card, so that the page knows which way to turn
        self.cards = []
        self.screen = None
        self.problem = ""
        self.on_end = lambda: None  # called when someone closes it on the laptop
        self.mirror = lambda: None  # the phone's own window, which already has a card
        self._lock = threading.RLock()
        self._opened_at = self._closed_at = float("-inf")
        self._full = False
        self._large = None
        self._was_in_front = None
        self._pictures = 0
        self._visit = 0
        self._windows = self._facts = True

    @property
    def is_open(self):
        return self.mode != "off"

    @property
    def front(self):
        return self.cards[self.at % len(self.cards)]

    @property
    def is_starting(self):
        """Whether the opening screen still hides the cards."""
        return self._full and time.monotonic() - self._opened_at < OPENING_SECONDS

    # --- opening and closing ---

    def open(self, screen, permit=lambda: None, windows=True, facts=True):
        """Show the ring on a screen. Raises PageError if its window can't be opened. permit: called
        when everything is ready but nothing can be seen yet, and stops it by raising something.
        windows, facts: whether it has the laptop's windows, and the time and the batteries around them."""
        with self._lock:
            self.page.start()
            self.screen, self._windows, self._facts = screen, windows, facts
            in_front = self.desk.in_front()
            self._was_in_front = in_front if in_front != self.page.window else None
            self.page.forget()
            try:
                self.page.cover(screen)
                self.cards = [Card("phone", "phone", "Your phone", "Phone screen")]
                self.cards += self._window_cards(self._open_now())
                self.cards += [Card("close", "close", "Close")]
                self.at, self.mode, self.problem = 0, "ring", ""
                self._visit += 1
                self._show_around({**self.look_around.last, "playing": None})  # that one is old by now
                if not self.page.done(self._send_cards("open"), ANSWER_SECONDS):
                    self.page.stop()
                    raise PageError(NO_ANSWER)
                permit()
            except Exception:
                self.mode = "off"
                self.page.vanish()
                self._forget()
                raise
            self._opened_at = time.monotonic()
            self._full = self._opened_at - self._closed_at > LONG_AGO
            self.page.send("start", full=self._full)
            self.page.appear(FADE_IN)
            if facts:
                threading.Thread(target=self._keep_looking, args=(self._visit,), daemon=True).start()

    def close(self):
        """Put everything away."""
        with self._lock:
            if not self.is_open:
                return
            self.mode = "off"
            self.skips.clear()
            self._closed_at = time.monotonic()
            if self.page.is_showing:
                self.page.done(self.page.send("close"), 1)
                self.page.vanish(FADE_OUT)
                if self._was_in_front and self.desk.exists(self._was_in_front):
                    self.desk.activate(self._was_in_front)
            self._put_back()
            self._forget()

    def _forget(self):
        """Drop the pictures here and in the page, which stays open out of sight: they are private."""
        self.page.forget()
        self.page.send("forget")

    def rect(self):
        """Where the ring is on the desktop, or None while something else is in front of it."""
        return self.page.rect() if self.page.is_showing else None

    def _window_closed(self, was_showing):
        """Someone closed or minimised the ring's window on the laptop itself."""
        if not was_showing:
            return  # it only waited behind what was chosen, and come_back() opens a new one
        with self._lock:
            if not self.is_open or self.page.is_showing:
                return  # by now it was closed, or opened again
            self.mode = "off"
            self._closed_at = time.monotonic()
            self._put_back()
            self._forget()
        self.on_end()

    def _put_back(self):
        large, self._large = self._large, None
        if large:
            large.put_back()

    @property
    def shows_a_window(self):
        """Whether one of the laptop's windows fills the screen. Then flicks to a side skip in what plays."""
        return self.mode == "item" and self.front.kind == "window"

    # --- choosing ---

    def turn(self, by):
        with self._lock:
            self.at += by
            self.problem = ""
            self.page.send("turn", at=self.at)
            return self.front

    def skip(self, way):
        """A flick to a side while a window fills the screen. Raises LookupError if nothing can skip."""
        with self._lock:
            if not self.shows_a_window:
                raise LookupError("The ring is back already.")
            return self.skips.skip(way, self.screen, self.light)

    def hurry(self):
        """Skip the rest of the opening screen."""
        self._full = False
        self.page.send("hurry")

    def zoom_in(self, waiting=False):
        """Let the front card fill the screen."""
        self.mode = "item"
        self.page.done(self.page.send("enter", waiting=waiting), 2.5)

    def show_window(self):
        """Open the window on the front card. Raises LookupError if that is not possible."""
        with self._lock:
            hwnd = self.front.window.hwnd
            if not self.desk.exists(hwnd):
                self.come_back("That window has been closed.")
                raise LookupError("That window has been closed.")
            self.zoom_in()
            self._large = self.desk.Large(hwnd, self.screen)
            if self._large.refused:
                self._large = None
                refused = "That program runs as administrator, so flickCast can't open it."
                self.come_back(refused)
                raise LookupError(refused)
            self.desk.activate(hwnd)
            time.sleep(SETTLE_SECONDS)
            self.step_aside()
            if self.desk.in_front() != hwnd:
                self.desk.activate(hwnd)
            self.skips.explain(self.screen, self.light)

    def step_aside(self):
        """Uncover what is behind the ring now."""
        self.page.vanish(CROSS_FADE)

    def come_back(self, problem=""):
        """From one thing on the full screen to the ring around it. Raises PageError if the ring's
        window can't be opened any more."""
        with self._lock:
            if not self.is_open:
                return  # someone closed it in the meantime
            self.skips.clear()
            self.problem = problem
            if self.page.is_showing:
                self.mode = "ring"
                self._refresh()
                self._send_cards("prepare", problem=problem)
                self.page.send("back", problem=problem)
                return
            self.page.start()
            self._refresh()
            if not self._prepare():
                self.page.stop()  # it may have crashed, so give it one more chance
                self.page.start()
                if not self._prepare():
                    self.page.stop()
                    raise PageError(NO_ANSWER)
            self.page.appear()
            self.mode = "ring"
            self.page.done(self.page.send("back", problem=problem), 1)
            if self._large:
                self._put_back()
                time.sleep(SETTLE_SECONDS)
                if self.desk.in_front() != self.page.window:  # a maximised window takes the keyboard
                    self.desk.activate(self.page.window)

    def _prepare(self):
        """Draw the ring's window as it has to look when it appears again."""
        self.page.cover(self.screen)
        self._show_around(self.look_around.last)
        return self.page.done(self._send_cards("prepare", zoomed=True, problem=self.problem), 3)

    # --- the cards ---

    def _own(self):
        return {self.page.window, self.mirror()}

    def _open_now(self):
        return self.desk.in_order(self._own()) if self._windows else []

    def _send_cards(self, do, **more):
        self.light = self.is_light()
        return self.page.send(do, cards=[card.for_page() for card in self.cards], at=self.at, light=self.light, **more)

    def _look_at(self, hwnds):
        width, height = self.screen.width, self.screen.height
        scale = min(width / 1280, height / 720)
        return self.desk.look_at(hwnds, (width, height), (CARD[0] * scale, CARD[1] * scale))

    def _window_cards(self, hwnds):
        cards = []
        for window in self._look_at(hwnds):
            card = Card(f"window-{window.hwnd}", "window", window.title or window.app)
            self._look(card, window)
            cards.append(card)
        return cards

    def _look(self, card, window):
        card.window = window
        card.name = window.title or window.app
        if window.app:
            card.about = f"{window.app}{', minimised' if window.minimised else ''}"
        else:  # Windows doesn't tell which program some windows belong to
            card.about = "Minimised" if window.minimised else "Window"
        card.looks = {"app": window.app}
        for what, data in (("large", window.picture), ("picture", window.small), ("icon", window.icon)):
            if data:
                card.looks[what] = self._keep(data)
        if window.picture:
            card.looks["shape"] = shape(window.picture)
        window.picture = window.small = window.icon = None  # the page has them until the ring closes

    def _keep(self, data):
        self._pictures += 1
        return self.page.keep(str(self._pictures), data)

    def _refresh(self):
        """Windows can have come and gone. Those that are still there keep their places."""
        front = self.front
        open_now = self._open_now()
        known = {card.window.hwnd: card for card in self.cards if card.window}
        if front.window and front.window.hwnd in open_now:
            self._look(front, self._look_at([front.window.hwnd])[0])
        kept = [card for card in self.cards if not card.window or card.window.hwnd in open_now]
        fresh = self._window_cards([hwnd for hwnd in open_now if hwnd not in known])
        place = next((i for i, card in enumerate(self.cards) if card is front), 0)
        self.cards = kept[:-1] + fresh + kept[-1:]
        # If the front card itself is gone, the next one takes its place.
        self.at = self.cards.index(front) if front in kept else min(place, len(self.cards) - 1)
        used = {address.removeprefix("picture/") for card in self.cards for key, address in card.looks.items()
                if key in ("large", "picture", "icon")}
        self.page.forget(but=used)

    def show_phone(self, picture):
        """Put what is on the phone's screen on its card."""
        with self._lock:
            if not self.is_open or not picture:
                return
            card = self.cards[0]
            card.looks = {"picture": self._keep(picture), "shape": shape(picture)}
            self.page.send("picture", id=card.id, **card.looks)

    # --- what is around them ---

    def _show_around(self, facts):
        self.page.send("around", **(facts if self._facts else {"clock": False}))

    def _keep_looking(self, visit):
        """Keep the batteries, the Wi-Fi and what is playing right, for as long as the ring is open."""
        slow_at = float("-inf")
        shown = None
        while self._visit == visit and self.is_open:
            if self.mode == "ring":
                slowly = time.monotonic() - slow_at > SLOW_SECONDS
                slow_at = time.monotonic() if slowly else slow_at
                for facts in self.look_around.look(slowly):
                    if facts != shown and self._visit == visit and self.is_open:
                        shown = dict(facts)
                        self._show_around(facts)
            time.sleep(AROUND_SECONDS)


class Around:
    """Collects what the ring shows next to its cards. phone_battery is asked over adb."""

    def __init__(self, phone_battery=lambda: None):
        self.phone_battery = phone_battery
        self.last = {"laptop": None, "phone": None, "wifi": None, "playing": None}

    def look(self, slowly):
        """Yields all the facts each time one of them is known, the quick ones first."""
        asked = [("playing", media.playing)]
        if slowly:
            asked = [("laptop", around.battery), ("wifi", around.wifi), *asked, ("phone", self.phone_battery)]
        for name, ask in asked:
            self.last = {**self.last, name: ask()}
            yield self.last
