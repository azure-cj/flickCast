"""Work out flick thresholds from recordings made with "flick.py log"."""

import csv
import math
import statistics
from dataclasses import dataclass, replace

from detector import Detector, Sample, Thresholds

COLUMNS = ["t", "gx", "gy", "gz", "ax", "ay", "az", "cue"]


def load(paths):
    """([samples of each flick], [samples of each handling recording])"""
    flicks, other = [], []
    for path in paths:
        by_cue = {}
        with open(path, newline="") as f:
            for row in csv.DictReader(f):
                v = [float(row[name]) for name in COLUMNS[:7]]
                by_cue.setdefault(int(row["cue"]), []).append(Sample(v[0], tuple(v[1:4]), tuple(v[4:7])))
        cues = sorted(c for c in by_cue if c > 0)
        if not cues:
            other += [by_cue[c] for c in by_cue]
        for cue in cues:
            # The second before the cue shows whether the phone was calm.
            lead = [s for s in by_cue.get(cue - 1, []) if by_cue[cue][0].t - s.t < 1.0]
            flicks.append(lead + by_cue[cue])
    return flicks, other


def seconds(samples):
    return samples[-1].t - samples[0].t if samples else 0.0


def bursts(samples, thresholds):
    """Every burst of motion along the axis, flick or not."""
    # A peak nobody can reach makes the detector measure each burst and move on.
    detector = Detector(replace(thresholds, peak_rotation=math.inf))
    found = []
    for sample in samples:
        detector.feed(sample)
        if detector.last_burst and (not found or found[-1] is not detector.last_burst):
            found.append(detector.last_burst)
    return found


def strongest(samples, thresholds):
    return max(bursts(samples, thresholds), key=lambda b: b.peak, default=None)


def count_flicks(samples, thresholds):
    detector = Detector(thresholds)
    return sum(detector.feed(s) is not None for s in samples)


@dataclass(frozen=True)
class Score:
    caught: int
    flicks: int
    false_alarms: int
    minutes: float

    def __str__(self):
        text = f"catches {self.caught} of {self.flicks} flicks"
        if self.minutes:
            text += f", {self.false_alarms} false alarms in {self.minutes:.1f} min of handling"
        return text


def score(flicks, other, thresholds):
    return Score(
        caught=sum(count_flicks(f, thresholds) > 0 for f in flicks),
        flicks=len(flicks),
        false_alarms=sum(count_flicks(o, thresholds) for o in other),
        minutes=sum(seconds(o) for o in other) / 60,
    )


def find_axis(flicks):
    """The signed axis with the strongest bursts. The return swing is weaker."""
    def typical(axis):
        found = [strongest(f, Thresholds(axis=axis)) for f in flicks]
        return statistics.median(b.peak if b else 0.0 for b in found)

    return max(("-x", "x", "-y", "y", "-z", "z"), key=typical)


def suggest(flicks, other):
    """Loose enough for the recorded flicks, as strict as the handling requires.

    Returns the thresholds, and how many flicks were too weak to count.
    """
    base = Thresholds(axis=find_axis(flicks))
    found = sorted((b for f in flicks if (b := strongest(f, base))), key=lambda b: b.peak)
    if not found:
        return base, len(flicks)
    # A missed cue or a shifted grip is not a flick, and would loosen everything.
    typical = statistics.median(b.peak for b in found)
    found = [b for b in found if b.peak >= typical / 2]
    weak = len(flicks) - len(found)
    if len(found) >= 8:
        found = found[1:]  # and neither should the weakest real one

    weakest = found[0].peak
    result = replace(
        base,
        start_rotation=min(base.start_rotation, 0.4 * weakest),
        peak_rotation=0.75 * weakest,
        max_duration_ms=max(200, 1.4 * max(b.duration_ms for b in found)),
        min_angle=0.6 * min(b.angle for b in found),
        max_angle=min(180, 1.3 * max(b.angle for b in found)),
        axis_share=max(0.5, 0.85 * min(b.share for b in found)),
        min_jolt=0.6 * min(b.jolt for b in found),
        calm_rotation=min(4.0, max(1.5, 1.5 * max(b.calm for b in found if math.isfinite(b.calm))))
        if any(math.isfinite(b.calm) for b in found) else base.calm_rotation,
    )
    # If handling still sets it off, ask for a faster flick, but only while that
    # doesn't cost any recorded flicks.
    best = tidy(result)
    best_score = score(flicks, other, best)
    step = 0
    while best_score.false_alarms and step < 10:
        step += 1
        stricter = tidy(replace(result, peak_rotation=weakest * (0.75 + 0.025 * step)))
        new_score = score(flicks, other, stricter)
        if new_score.caught < best_score.caught:
            break
        best, best_score = stricter, new_score
    return best, weak


def tidy(t):
    return replace(
        t,
        peak_rotation=round(t.peak_rotation, 1), start_rotation=round(t.start_rotation, 1),
        max_duration_ms=round(t.max_duration_ms, -1), min_angle=round(t.min_angle),
        max_angle=round(t.max_angle), axis_share=round(t.axis_share, 2),
        min_jolt=round(t.min_jolt, 1), calm_rotation=round(t.calm_rotation, 1),
    )


def as_settings(t):
    """The lines to put in config.ini."""
    return {
        "axis": t.axis,
        **{name: f"{getattr(t, name):g}" for name in (
            "peak_rotation", "start_rotation", "max_duration_ms", "min_angle", "max_angle",
            "axis_share", "min_jolt", "calm_rotation",
        )},
    }
