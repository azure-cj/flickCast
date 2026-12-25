"""Temporary: what the Python detector says about simulated motion, for ParityTest.kt."""

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests import motion
import tuning
from detector import Detector, Thresholds


def rows(samples):
    return [[s.t, *s.gyro, *s.accel] for s in samples]


with open(sys.argv[1], "w") as out:
    for make in [motion.flick, motion.flick_held_steady, *motion.HANDLING]:
        for every in (0.02, 0.067):
            for seed in range(30):
                samples = make(random.Random(seed), every)
                detector, events = Detector(Thresholds()), []
                for s in samples:
                    detector.last_reason = ""
                    if detector.feed(s):
                        events.append("flick")
                    elif detector.last_reason:
                        events.append(detector.last_reason.split(" (")[0])
                print(json.dumps({"name": f"{make.__name__} {seed} {every}", "events": events, "samples": rows(samples)}), file=out)
    for start in range(5):
        flicks = [motion.flick(random.Random(1000 * start + i), 0.02) for i in range(10)]
        other = [f(random.Random(1000 * start + i), 0.02) for i in range(2) for f in motion.HANDLING]
        best, _ = tuning.suggest(flicks, other)
        settings = {k: v if k == "axis" else float(v) for k, v in tuning.as_settings(best).items()}
        print(json.dumps({"tuning": settings, "flicks": [rows(f) for f in flicks], "other": [rows(o) for o in other]}), file=out)
