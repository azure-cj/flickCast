"""The flick detector against simulated motion. Real recordings are the real test:
see "python flick.py suggest" on the phone."""

import random
import unittest

from tests import motion
from detector import Detector, Thresholds

RUNS = 60


def flicks(samples, thresholds=Thresholds()):
    detector = Detector(thresholds)
    return sum(detector.feed(s) is not None for s in samples)


class FlickCase(unittest.TestCase):
    def rate(self, every, make=motion.flick, thresholds=Thresholds()):
        counts = [flicks(make(random.Random(seed), every), thresholds) for seed in range(RUNS)]
        self.assertLessEqual(max(counts), 1, "one flick must never count twice")
        return sum(counts) / RUNS

    def test_fast_sensor(self):
        self.assertGreaterEqual(self.rate(0.02), 0.9)

    def test_termux_sensor_rate(self):
        self.assertGreaterEqual(self.rate(0.067), 0.9)

    def test_flick_held_steady_at_the_end(self):
        # A low speed limit, so that only the check for lying still can reject them.
        gentle = Thresholds(peak_rotation=5)
        self.assertGreaterEqual(self.rate(0.067, motion.flick_held_steady, gentle), 0.95)

    def test_two_flicks_a_few_seconds_apart_both_count(self):
        rng = random.Random(3)
        first = motion.flick(rng)
        second = [motion.Sample(s.t + 3.0, s.gyro, s.accel) for s in motion.flick(rng)]
        gap = motion.simulate(rng, 60, [], 0.4)
        filler = [motion.Sample(s.t + 2.6, s.gyro, s.accel) for s in gap]
        self.assertEqual(flicks(first + filler + second), 2)

    def test_backward_flick_does_not_count(self):
        for seed in range(20):
            self.assertEqual(flicks(motion.flick(random.Random(seed)), Thresholds(axis="+x")), 0)

    def test_a_stalled_stream_is_not_joined_up(self):
        samples = motion.flick(random.Random(1))
        cut = [s if s.t < 1.25 else motion.Sample(s.t + 5, s.gyro, s.accel) for s in samples]
        self.assertEqual(flicks(cut), 0)

    def test_settings_are_checked(self):
        self.assertEqual(Thresholds.from_section({"axis": "y", "min_jolt": "6"}).min_jolt, 6.0)
        for bad in ({"axis": "up"}, {"min_jolt": "lots"}):
            with self.assertRaises(ValueError):
                Thresholds.from_section(bad)


class HandlingCase(unittest.TestCase):
    """One test per kind of handling, so they can run side by side."""


def _handling_test(make):
    def test(self):
        for every in (0.02, 0.067):
            for seed in range(RUNS):
                self.assertEqual(flicks(make(random.Random(seed), every)), 0, f"seed {seed}, {every} s")
    return test


for _make in motion.HANDLING:
    setattr(HandlingCase, f"test_{_make.__name__}", _handling_test(_make))


if __name__ == "__main__":
    unittest.main()
