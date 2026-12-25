"""Simulated phone motion: what the gyroscope and accelerometer would report."""

import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "phone"))

from detector import GRAVITY, Sample  # noqa: E402

STEP = 0.004
ARM = 0.15  # metres from wrist to sensor


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def simulate(rng, tilt, pulses, total, every=0.02, tremor=0.12, shocks=(), sway=None, still_after=None, fall=(0, 0)):
    """tilt: degrees, 0 is flat on its back and 90 is upright.
    pulses: (start, duration, (x, y, z) peak rad/s), each a smooth half sine.
    shocks: (time, m/s^2) knocks. fall: (start, end) of flying freely. sway: (hertz, rad/s, m/s^2) for walking.
    """
    down = (0.0, GRAVITY * math.sin(math.radians(tilt)), GRAVITY * math.cos(math.radians(tilt)))
    samples, last, t = [], (0.0, 0.0, 0.0), 0.0
    due = rng.uniform(0, every)
    phase = rng.uniform(0, 6.28)
    while t < total:
        gyro = [0.0, 0.0, 0.0]
        for start, duration, peak in pulses:
            if start <= t < start + duration:
                shape = math.sin(math.pi * (t - start) / duration)
                for i in range(3):
                    gyro[i] += peak[i] * shape
        push = [0.0, 0.0, 0.0]
        if sway:
            wave = math.sin(2 * math.pi * sway[0] * t + phase)
            gyro[0] += sway[1] * wave
            gyro[1] += sway[1] * 0.6 * math.cos(2 * math.pi * sway[0] / 2 * t + phase)
            push[1] += sway[2] * wave
        # Gravity seen from the turning phone.
        turn = cross(gyro, down)
        down = tuple(d - c * STEP for d, c in zip(down, turn))
        size = math.sqrt(sum(d * d for d in down))
        down = tuple(d * GRAVITY / size for d in down)
        spin_up = tuple((g - p) / STEP for g, p in zip(gyro, last))
        last = tuple(gyro)
        # The sensor sits ARM along y from the pivot.
        arm = (0.0, ARM, 0.0)
        swing = cross(spin_up, arm)
        pull = cross(gyro, cross(gyro, arm))
        for when, size in shocks:
            if when <= t < when + 0.03:
                push[2] += size
        if t >= due:
            shake = 0.005 if still_after is not None and t > still_after else tremor
            weight = 0.0 if fall[0] <= t < fall[1] else 1.0
            samples.append(Sample(
                t,
                tuple(g + rng.gauss(0, shake) for g in gyro),
                tuple(weight * (d + s + c) + p + rng.gauss(0, 0.05 + shake) for d, s, c, p in zip(down, swing, pull, push)),
            ))
            due += every * rng.uniform(0.7, 1.3)
        t += STEP
    return samples


def bell(degrees, duration):
    """Peak rad/s of a half sine that turns this far in this time."""
    return math.radians(degrees) * math.pi / 2 / duration


def flick(rng, every=0.02):
    duration = rng.uniform(0.11, 0.22)
    peak = rng.uniform(10, 17)
    side = [rng.uniform(-0.3, 0.3) * peak for _ in range(2)]
    pulses = [
        (1.0, 0.2, (rng.uniform(0, 3), 0, 0)),
        (1.2, duration, (-peak, *side)),
        (1.2 + duration + rng.uniform(0.02, 0.1), rng.uniform(0.2, 0.35), (peak * rng.uniform(0.2, 0.5), 0, 0)),
    ]
    return simulate(rng, rng.uniform(35, 80), pulses, 2.6, every)


def flick_held_steady(rng, every=0.02):
    """Ends pointing flat at the TV and stays there, with no swing back."""
    tilt = rng.uniform(45, 75)
    duration = rng.uniform(0.11, 0.18)
    pulses = [(1.2, duration, (-bell(tilt + rng.uniform(-8, 8), duration), rng.uniform(-2, 2), 0))]
    return simulate(rng, tilt, pulses, 2.4, every, tremor=0.05)


def pocket(rng, every=0.02):
    duration = rng.uniform(0.4, 0.9)
    turn = bell(rng.uniform(110, 160), duration)
    pulses = [(1.0, duration, (-turn, rng.uniform(-2, 2), rng.uniform(-3, 3)))]
    return simulate(rng, rng.uniform(40, 75), pulses, 2.8, every, shocks=[(1.0 + duration, 6)])


def put_down(rng, every=0.02):
    tilt = rng.uniform(30, 65)
    duration = rng.uniform(0.18, 0.6)
    pulses = [(1.0, duration, (-bell(tilt, duration), rng.uniform(-0.5, 0.5), 0))]
    return simulate(rng, tilt, pulses, 2.4, every, shocks=[(1.0 + duration, rng.uniform(5, 25))],
                    still_after=1.03 + duration)


def pick_up(rng, every=0.02):
    duration = rng.uniform(0.2, 0.6)
    return simulate(rng, 0, [(1.0, duration, (bell(rng.uniform(40, 70), duration), 1, 0))], 2.4, every)


def turn_sideways(rng, every=0.02):
    duration = rng.uniform(0.2, 0.5)
    turn = bell(90, duration) * rng.choice((-1, 1))
    return simulate(rng, rng.uniform(40, 75), [(1.0, duration, (rng.uniform(-2, 2), 0, turn))], 2.4, every)


def to_the_ear(rng, every=0.02):
    duration = rng.uniform(0.35, 0.7)
    pulses = [(1.0, duration, (bell(60, duration), bell(rng.uniform(60, 100), duration), rng.uniform(-2, 2)))]
    return simulate(rng, 45, pulses, 2.6, every)


def show_someone(rng, every=0.02):
    duration = rng.uniform(0.25, 0.5)
    turn = bell(rng.uniform(120, 180), duration) * rng.choice((-1, 1))
    return simulate(rng, rng.uniform(50, 80), [(1.0, duration, (rng.uniform(-2, 2), turn, 0))], 2.6, every)


def shake(rng, every=0.02):
    half = rng.uniform(0.09, 0.14)
    peak = rng.uniform(9, 16)
    pulses = [(1.0 + i * half, half, (peak * (-1) ** (i + 1), 0, 0)) for i in range(rng.randint(6, 12))]
    return simulate(rng, 60, pulses, 3.4, every)


def walk(rng, every=0.02):
    return simulate(rng, 50, [], 6, every, sway=(rng.uniform(1.6, 2.2), rng.uniform(0.6, 1.8), rng.uniform(2, 5)))


def jog(rng, every=0.02):
    return simulate(rng, 50, [], 6, every, sway=(rng.uniform(2.4, 3), rng.uniform(3, 6), rng.uniform(6, 14)))


def toss(rng, every=0.02):
    pulses = [(1.0, rng.uniform(0.5, 0.8), (-rng.uniform(7, 14), rng.uniform(-4, 4), rng.uniform(-3, 3)))]
    return simulate(rng, 50, pulses, 2.6, every, shocks=[(1.6, 30)], still_after=1.9)


def toss_onto_sofa(rng, every=0.02):
    tilt = rng.uniform(40, 65)
    duration = rng.uniform(0.15, 0.3)
    away = 1.0 + duration
    landing = away + rng.uniform(0.2, 0.5)
    pulses = [(1.0, duration, (-bell(tilt * rng.uniform(0.7, 1), duration), rng.uniform(-1, 1), 0))]
    return simulate(rng, tilt, pulses, 2.6, every, shocks=[(landing, 25)], fall=(away, landing),
                    still_after=landing + 0.15)


HANDLING = [pocket, put_down, pick_up, turn_sideways, to_the_ear, show_someone, shake, walk, jog, toss,
            toss_onto_sofa]
