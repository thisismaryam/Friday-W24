"""A small timer inside the running app: runs named jobs every N seconds on one background thread.

FRIDAY uses it for the 30-day retention cleanup and the alert checker. A job that raises is logged and tried again
next time: it never stops the others, and it never stops the server.
"""
import logging
import threading
import time

log = logging.getLogger("friday.scheduler")


class Scheduler:
    def __init__(self, tick=0.2, clock=time.monotonic):
        self.tick, self.clock = tick, clock
        self.jobs = {}          # name -> {"every", "fn", "next", "runs", "errors", "last_error"}
        self._stop = threading.Event()
        self._thread = None

    def add(self, name, every_s, fn, run_now=True):
        self.jobs[name] = {"every": every_s, "fn": fn, "next": self.clock() if run_now else self.clock() + every_s,
                           "runs": 0, "errors": 0, "last_error": None}

    def run_job(self, name):
        job = self.jobs[name]
        try:
            job["fn"]()
        except Exception as exc:  # noqa: BLE001 - a failing job must not kill the loop
            job["errors"] += 1
            job["last_error"] = f"{type(exc).__name__}: {exc}"
            log.exception("scheduled job %s failed", name)
        job["runs"] += 1

    def run_due(self):
        now = self.clock()
        for name, job in list(self.jobs.items()):
            if now >= job["next"]:
                job["next"] = now + job["every"]
                self.run_job(name)

    def _loop(self):
        while not self._stop.is_set():
            self.run_due()
            self._stop.wait(self.tick)

    def start(self):
        if self._thread and self._thread.is_alive():
            return self
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="friday-scheduler", daemon=True)
        self._thread.start()
        return self

    def stop(self, timeout=5):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout)
