"""Run every test in its own process, a few at a time. Those that watch the ring's real window
move come last and alone, because on a busy computer it moves too slowly.

    python tests/run_all.py           everything
    python tests/run_all.py pair      only tests with "pair" in their name
"""

import concurrent.futures
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def names(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from names(item)
        else:
            yield item.id()


def run(name):
    done = subprocess.run([sys.executable, "-m", "unittest", name], cwd=ROOT,
                          capture_output=True, text=True, errors="replace")
    return name, done.returncode, done.stderr


def main():
    sys.path.insert(0, str(ROOT))
    began = time.monotonic()
    tests = list(names(unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))))
    tests = [t for t in tests if all(word in t for word in sys.argv[1:])]
    alone = [t for t in tests if ".PageCase." in t]
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        results = list(pool.map(run, [t for t in tests if t not in alone]))
    results += map(run, alone)
    failed = [r for r in results if r[1] != 0]
    for name, _, output in failed:
        print(f"FAILED {name}\n{output}")
    print(f"{len(results) - len(failed)} of {len(results)} passed in {time.monotonic() - began:.0f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
