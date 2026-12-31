#!/usr/bin/env python3
"""Run a command while holding an exclusive flock on a shared lock file.
Usage: run_locked.py LOCKFILE [--wait SECONDS] -- CMD [ARGS...]
Used so the weekday calendar pull and the hourly Scoutbook feed fetch never overlap."""
import fcntl, os, sys, time
args = sys.argv[1:]
if "--" not in args or not args:
    sys.exit("usage: run_locked.py LOCKFILE [--wait SECONDS] -- CMD ...")
i = args.index("--"); opts, cmd = args[:i], args[i + 1:]
lock = opts[0]; wait = int(opts[opts.index("--wait") + 1]) if "--wait" in opts else 900
fh = open(lock, "a+")
deadline = time.time() + wait
while True:
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB); break
    except BlockingIOError:
        if time.time() > deadline:
            print(f"{time.strftime('%F %T')} lock busy ({lock}) after {wait}s; skipping: {' '.join(cmd)}", flush=True)
            sys.exit(75)
        time.sleep(5)
os.environ["PACK123_FEEDS_LOCKED"] = "1"
os.set_inheritable(fh.fileno(), True)   # child keeps the lock until it exits
os.execvp(cmd[0], cmd)
