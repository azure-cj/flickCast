"""Flicks to a side while a window fills the screen: they skip in the film or go to another song."""

import media
import windows


class Skips:
    def __init__(self, desk=windows, player=media):
        self.desk, self.player = desk, player

    def skip(self, way):
        """Skip on (way 1) or back (-1). Returns what the phone is told, which ends up in logs, so it
        names no film or song. Raises LookupError if nothing plays that can skip."""
        now = self.player.skip(way, *self.desk.title_and_program(self.desk.in_front()))
        if not now:
            raise LookupError("Nothing to skip here.")
        if now.kind == "song":
            return "Next song." if way > 0 else "Previous song."
        if not now.moved:
            return "Already at the end." if way > 0 else "Already at the start."
        return f"{abs(now.moved)} s {'on' if way > 0 else 'back'}."
