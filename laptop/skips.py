"""Flicks to a side while a window fills the screen: they skip in the film or go to another song, and
say so in a shape that slides in over it. The ring's page draws that, so it looks like the ring."""

import threading
import time

import media
import windows
from glass import LEAVES, Glass

STAYS, STAYS_QUIET = 1.5, 2.5  # seconds that it says what a flick did, or that nothing could skip
HINT_WAITS, HINT_STAYS = 0.4, 6.0
FOLLOWS = 3.0  # how long a player gets to say which song it plays now,
RESTARTED = 1.0  # and to change the song at all. After that it has gone back to the start of the same one
RESTARTS = 3.0  # which is what most players do with a song that has played for this long
HINTS = {"film": ("Flick left: skip 10 s", "Flick right: back 10 s"),
         "song": ("Flick left: next song", "Flick right: start again")}


def clock(seconds, like):
    """"1:02:03", or "2:03" if the whole film, "like", is shorter than an hour."""
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes // 60}:{minutes % 60:02}:{seconds:02}" if like >= 3600 else f"{minutes}:{seconds:02}"


class Skips:
    """known: a file that is there once someone has skipped, and needs no hint any more."""

    def __init__(self, page, desk=windows, player=media, glass=None, known=None):
        self.page, self.desk, self.player, self.glass = page, desk, player, glass or Glass()
        self._known_file, self._known = known, bool(known and known.exists())
        self._lock = threading.Lock()
        self._turn = 0  # counts the flicks, so that what an older one still finds out is dropped
        self._last = None  # way, what it skipped in, when it leaves the screen, and all seconds together

    def _in_front(self):
        return self.desk.title_and_program(self.desk.in_front())

    def skip(self, way, screen, light):
        """Skip on (way 1) or back (-1). Returns what the phone is told, which ends up in logs, so it
        names no film or song. Raises LookupError if nothing plays that can skip."""
        now = self.player.skip(way, *self._in_front())
        kind = now.kind if now else None
        with self._lock:
            self._turn += 1
            turn, last = self._turn, self._last
            again = last and last[:2] == (way, kind) and time.monotonic() < last[2]
            total = (last[3] if again else 0) + (now.moved if now else 0)
            self._last = way, kind, time.monotonic() + STAYS + LEAVES, total
        show = _Teller(self, turn, way, screen, light)
        if not now:
            show("Nothing to skip", "", "Flick forward to go back to the ring.", quiet=True)
            raise LookupError("Nothing to skip here.")
        self._learned()
        if kind == "film":
            words = f"{'+' if total > 0 else '\N{MINUS SIGN}'}{abs(total)} s"
            if not total:
                words = "At the end" if way > 0 else "At the start"
            show(words, clock(now.at, now.length), f"of {clock(now.length, now.length)}", part=now.at / now.length)
            if not now.moved:
                return "Already at the end." if way > 0 else "Already at the start."
            return f"{abs(now.moved)} s {'on' if way > 0 else 'back'}."
        said = "Next song" if way > 0 else "Previous song"
        restarts = way < 0 and now.at > RESTARTS and not again
        if restarts:
            show("From the start", "", ", ".join(filter(None, now.name)))
        else:
            show(said)
        threading.Thread(target=self._follow, args=(show, said, now.name, way > 0 or restarts), daemon=True).start()
        return "From the start." if restarts else f"{said}."

    def _follow(self, show, said, name, settled):
        """A player says only a moment later which song it plays now. settled: if that is the same one
        as before, nothing has to be corrected."""
        began = time.monotonic()
        while (passed := time.monotonic() - began) < FOLLOWS:
            time.sleep(0.1)
            if show.turn != self._turn:
                return
            now = self.player.name()
            if now[0] and now != name:
                name, settled = now, True
                show(name[0], said, name[1])
            elif now == name and not settled and passed > RESTARTED:
                settled = True
                show("From the start", "", ", ".join(filter(None, name)))

    def explain(self, screen, light):
        """A window fills the screen now. If something plays, say what flicks to a side do."""
        if not self._known:
            threading.Thread(target=self._explain, args=(self._turn, screen, light), daemon=True).start()

    def _explain(self, turn, screen, light):
        time.sleep(HINT_WAITS)
        now = self.player.look(*self._in_front())
        if now and now.kind:
            left, right = HINTS[now.kind]
            _Teller(self, turn, None, screen, light).draw("hint", self.glass.hint, HINT_STAYS, left=left, right=right)

    def _learned(self):
        self._known = True
        try:
            if self._known_file:
                self._known_file.touch()
        except OSError:
            pass  # then it explains itself again after the next start

    def clear(self):
        """The ring comes back, or everything closes."""
        with self._lock:
            self._turn += 1
            self._last = None
            self.glass.clear()


class _Teller:
    """Shows what one flick did, until there is another one."""

    def __init__(self, skips, turn, way, screen, light):
        self.skips, self.turn, self.way, self.screen, self.light = skips, turn, way, screen, light

    def __call__(self, words, first="", second="", part=None, quiet=False):
        self.draw("skip", self.skips.glass.skip, STAYS_QUIET if quiet else STAYS, self.way, way=self.way,
                  words=words, first=first, second=second, part=part, quiet=quiet)

    def draw(self, what, put, stays, *where, **more):
        scale = min(self.screen.width / 1280, self.screen.height / 720)
        picture = self.skips.page.draw(what, light=self.light, scale=scale, **more)
        with self.skips._lock:
            if picture and self.turn == self.skips._turn:
                put(self.screen, scale, picture, stays, *where)
