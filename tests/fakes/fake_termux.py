"""Stands in for the Termux commands. Its state is the JSON file named by FAKE_TERMUX.

termux-sensor prints frames the way Termux:API does: pretty-printed, every 20 ms,
although the values change only when the recording has a new sample.
"""

import json
import os
import sys
import time

path = os.environ["FAKE_TERMUX"]
with open(path) as f:
    state = json.load(f)
name, args = os.path.basename(sys.argv[1]), sys.argv[2:]
with open(path + ".calls", "a") as f:
    f.write(json.dumps([name, *args]) + "\n")

if name == "getprop":
    print(state["screen"])
elif name == "termux-wifi-connectioninfo":
    print(json.dumps(state["wifi"], indent=2))
elif name == "termux-sensor" and args == ["-l"]:
    print(json.dumps({"sensors": state["sensors"]}, indent=2))
elif name == "termux-sensor" and args == ["-c"]:
    print("Sensor cleanup successful!")
elif name == "termux-sensor":
    gyro, accel = args[args.index("-s") + 1].split(",")
    print("{}")
    print("Some warning that is not JSON")
    began, shown = time.monotonic(), None
    samples = [] if state["silent"] else state["samples"]
    i = 0
    while True:
        now = time.monotonic() - began
        while i < len(samples) and samples[i][0] <= now:
            shown = samples[i]
            i += 1
        if shown:
            print(json.dumps({gyro: {"values": shown[1:4]}, accel: {"values": shown[4:7]}}, indent=2), flush=True)
        if samples and i == len(samples):
            samples, i = [], 0
            with open(path + ".calls", "a") as f:
                f.write(json.dumps(["recording over"]) + "\n")
        if now > 60:
            break
        time.sleep(0.02)
