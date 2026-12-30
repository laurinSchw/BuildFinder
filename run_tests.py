"""Runs the fast test suite, one process per test case, a few side by side.

    python run_tests.py            fast tests, no Path of Building needed
    python run_tests.py engine     tests that need Path of Building
    python run_tests.py all
"""
import os
import re
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
WORKERS = int(os.environ.get("BUILDFINDER_WORKERS") or max(1, (os.cpu_count() or 4) // 4))   # leaves 75 % of the PC free
LOW = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def ids(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from ids(test)
        else:
            yield test.id()


def main() -> int:
    which = sys.argv[1] if len(sys.argv) > 1 else "fast"
    sys.path.insert(0, HERE)
    os.chdir(HERE)
    names = sorted(ids(unittest.defaultTestLoader.discover("tests", top_level_dir=HERE)))
    if which != "all":
        names = [n for n in names if ("test_engine" in n) == (which == "engine")]
    alone = [n for n in names if "WholeSearch" in n and "test_engine" not in n]     # these take the longest
    by_class = {}
    for name in names:
        if name not in alone:
            by_class.setdefault(name.rsplit(".", 1)[0], []).append(name)
    engine = [names for case, names in by_class.items() if "test_engine" in case]
    jobs = engine + [[n] for n in alone] + [names for names in by_class.values() if names not in engine]

    def run(job):
        return job, subprocess.run([sys.executable, "-m", "unittest", *job], cwd=HERE,
                                   capture_output=True, text=True, creationflags=LOW)

    began, failed, skipped = time.time(), 0, 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for job, done in pool.map(run, jobs):
            for line in done.stderr.splitlines()[-1:]:          # "OK (skipped=3)" is no success for the whole group
                count = re.search(r"skipped=(\d+)", line)
                skipped += int(count[1]) if count else 0
            if done.returncode:
                failed += 1
                print(done.stderr[-4000:])
    print(f"{len(names)} tests, {failed} groups failed, {time.time() - began:.0f} s")
    if skipped:
        print(f"{skipped} tests or groups were SKIPPED. Without Path of Building nothing that needs it is tested.")
    return 1 if failed or not names else 0


if __name__ == "__main__":
    sys.exit(main())
