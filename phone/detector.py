"""Decide whether a stretch of motion was one sharp forward flick.

Android's axes, with the phone upright in front of you: x points right, y points
to the top edge, z points out of the screen. Tipping the top edge away from you,
towards the TV, is a negative rotation around x.

A flick is one short, strong burst of rotation around that axis. Ordinary
handling fails at least one of these tests:

    pocketing      slower, turns further, and ends upside down
    putting down   slower, and then lies perfectly still
    tossing        weightless afterwards
    shaking        more than one burst
    walking        no strong burst, and no calm moment before one
    turning        the rotation is around another axis
"""

import math
from collections import deque
from dataclasses import dataclass, fields

GRAVITY = 9.81
AXES = {"x": 0, "y": 1, "z": 2}


@dataclass(frozen=True)
class Sample:
    t: float       # seconds
    gyro: tuple    # rad/s around x, y, z
    accel: tuple   # m/s^2 along x, y, z, gravity included


@dataclass(frozen=True)
class Thresholds:
    axis: str = "-x"
    peak_rotation: float = 7.0      # rad/s the burst must reach
    start_rotation: float = 3.0     # rad/s where a burst starts and ends
    max_duration_ms: float = 300    # longest burst
    min_angle: float = 20           # degrees turned during the burst
    max_angle: float = 165          # generous: few readings make this a rough estimate
    axis_share: float = 0.7         # how much of the rotation is around the axis
    min_jolt: float = 4.0           # m/s^2 away from plain gravity
    calm_rotation: float = 2.5      # rad/s allowed on average before the burst
    after_ms: float = 300           # how long to watch after the burst

    @classmethod
    def from_section(cls, section):
        values = {}
        for field in fields(cls):
            if field.name in section:
                text = section[field.name].strip()
                values[field.name] = text if field.name == "axis" else float(text)
        result = cls(**values)
        if result.axis.lstrip("+-") not in AXES:
            raise ValueError(f"axis must be x, y or z with an optional minus, not '{result.axis}'")
        return result

    @property
    def axis_index(self):
        return AXES[self.axis.lstrip("+-")]

    @property
    def axis_sign(self):
        return -1 if self.axis.startswith("-") else 1


@dataclass(frozen=True)
class Burst:
    """What one burst of rotation looked like."""

    start: float
    end: float
    peak: float
    angle: float
    share: float
    jolt: float
    calm: float          # average rotation just before; the wind-up is left out
    upright: bool        # screen towards you, top edge up, before the burst

    @property
    def duration_ms(self):
        return (self.end - self.start) * 1000


def norm(v):
    return math.sqrt(sum(x * x for x in v))


class Detector:
    HISTORY = 1.6        # seconds of samples kept
    WIND_UP = 0.30       # a flick often starts with a small pull back
    CALM_WINDOW = 0.40
    SHAKE_PAUSE = 0.80   # after shaking, wait for this long without a burst
    GAP = 0.30           # a longer hole in the data means the stream stalled

    def __init__(self, thresholds):
        self.t = thresholds
        self.reset()

    def reset(self):
        self.samples = deque()
        self.burst_start = None
        self.pending = None
        self.blocked_until = -math.inf
        self.last_reason = ""
        self.last_burst = None  # the latest one measured, flick or not

    def along(self, sample):
        """Rotation speed in the flick direction."""
        return self.t.axis_sign * sample.gyro[self.t.axis_index]

    def feed(self, sample):
        """Take the next sample. Returns the Burst when it completes a flick, else None.

        After every rejected burst, last_reason says which test it failed.
        """
        if self.samples and not 0 < sample.t - self.samples[-1].t < self.GAP:
            self.reset()
        self.samples.append(sample)
        while sample.t - self.samples[0].t > self.HISTORY:
            self.samples.popleft()

        speed = self.along(sample)
        if self.pending:
            result = self._watch_after(sample, speed)
            if result is not None:
                burst, self.pending = self.pending, None
                if speed >= self.t.start_rotation:
                    self.blocked_until = sample.t + self.SHAKE_PAUSE
                self.last_reason = result
                return burst if result == "" else None
            return None

        if sample.t < self.blocked_until:
            if speed >= self.t.start_rotation:
                self.blocked_until = sample.t + self.SHAKE_PAUSE
            return None

        if self.burst_start is None:
            if speed >= self.t.start_rotation:
                self.burst_start = sample.t
            return None
        if speed >= self.t.start_rotation:
            return None
        burst = self.last_burst = self.measure(self.burst_start, sample.t)
        self.burst_start = None
        self.last_reason = self.reject(burst)
        if not self.last_reason:
            self.pending = burst
        elif self.last_reason == "swinging back from the other way":
            self.blocked_until = sample.t + self.SHAKE_PAUSE
        return None

    def measure(self, start, end):
        inside = [s for s in self.samples if start <= s.t < end]
        # One sample either side, so a slow sensor doesn't lose the edges.
        before = [s for s in self.samples if s.t < start]
        edge = before[-1:] + inside + [s for s in self.samples if s.t >= end][:1]
        angle = total = 0.0
        for a, b in zip(edge, edge[1:]):
            dt = b.t - a.t
            angle += (max(self.along(a), 0) + max(self.along(b), 0)) / 2 * dt
            total += (norm(a.gyro) + norm(b.gyro)) / 2 * dt
        calm_end = start - self.WIND_UP
        quiet = [s for s in self.samples if calm_end - self.CALM_WINDOW <= s.t < calm_end]
        if quiet:
            calm = sum(norm(s.gyro) for s in quiet) / len(quiet)
            pose = [sum(s.accel[i] for s in quiet) / len(quiet) for i in range(3)]
        else:  # the stream only just started
            calm, pose = math.inf, (0, 0, 0)
        return Burst(
            start=start, end=end,
            peak=max(self.along(s) for s in inside),
            angle=math.degrees(angle),
            share=angle / total if total else 0.0,
            jolt=max(abs(norm(s.accel) - GRAVITY) for s in edge),
            calm=calm,
            upright=self.held_facing_user(pose),
        )

    @staticmethod
    def held_facing_user(accel):
        """Portrait, screen not facing down, top edge not pointing down."""
        x, y, z = accel
        return y > 1.0 and z > -3.0 and abs(x) < 6.5

    def reject(self, burst):
        """Why this burst is not a flick, or '' if it is one so far."""
        t = self.t
        if burst.peak < t.peak_rotation:
            return f"too gentle ({burst.peak:.1f} of {t.peak_rotation:g} rad/s)"
        if burst.duration_ms > t.max_duration_ms:
            return f"too slow ({burst.duration_ms:.0f} ms)"
        if not t.min_angle <= burst.angle <= t.max_angle:
            return f"turned {burst.angle:.0f} degrees"
        if burst.share < t.axis_share:
            return f"wrong direction ({burst.share:.0%} around {t.axis})"
        if burst.jolt < t.min_jolt:
            return f"no jolt ({burst.jolt:.1f} of {t.min_jolt:g} m/s2)"
        if burst.calm > t.calm_rotation:
            return "already moving before it"
        if max((-self.along(s) for s in self.samples if burst.start - self.WIND_UP <= s.t < burst.start), default=0) >= burst.peak:
            return "swinging back from the other way"
        if not burst.upright:
            return "not held upright, facing you"
        return ""

    def _watch_after(self, sample, speed):
        """None while still watching, '' for a flick, or why it is not one."""
        if speed >= max(self.t.start_rotation, 0.6 * self.pending.peak):
            return "more than one burst, like shaking"
        # Different readings only: one that is merely repeated proves nothing.
        falling = {s.accel for s in self.samples if sample.t - s.t <= 0.15}
        if len(falling) >= 2 and all(norm(a) < 3.0 for a in falling):
            return "tossed"
        if (sample.t - self.pending.end) * 1000 < self.t.after_ms:
            return None
        recent = [s for s in self.samples if sample.t - s.t <= 0.12]
        x, y, z = (sum(s.accel[i] for s in recent) / len(recent) for i in range(3))
        if y < -6.0 or z < -4.0:
            return "ended upside down or face down"
        if z > 9.0 and sum(norm(s.gyro) for s in recent) / len(recent) < 0.03:
            return "put down on something"  # stiller than a hand can hold it
        return ""
