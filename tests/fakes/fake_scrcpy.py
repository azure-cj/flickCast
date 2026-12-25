"""Stands in for scrcpy: opens a small window with the requested title and position."""

import json
import os
import sys
import time
import tkinter

options = dict(a[2:].split("=", 1) if "=" in a else (a[2:], "") for a in sys.argv[1:])
mode = options.get("fake", "")
if os.environ.get("FAKE_SCRCPY_ARGS"):
    with open(os.environ["FAKE_SCRCPY_ARGS"], "w") as f:
        json.dump({"args": sys.argv[1:], "adb": os.environ.get("ADB")}, f)
if mode == "refuse":
    print("[server] INFO: hello\nERROR: Could not find any ADB device\nERROR: Server connection failed", flush=True)
    sys.exit(1)
if mode == "nowindow":
    time.sleep(60)

root = tkinter.Tk()
root.title(options["window-title"])
root.geometry(f"160x60+{options['window-x']}+{options['window-y']}")
if mode == "stubborn":
    root.protocol("WM_DELETE_WINDOW", lambda: None)
if mode == "drop":
    root.after(700, lambda: os._exit(2))
root.after(60000, root.destroy)  # never outlive a crashed test
root.mainloop()
