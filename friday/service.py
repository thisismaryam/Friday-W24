"""FRIDAY's answer path, with the four signals measured on the way through. One question in, one metrics row out.

The status of a question's row, in this order:
  giveup     the model did not answer within the timeout: the asker was left waiting and would have given up
  error      the model failed (down, out of quota, unreadable) or FRIDAY itself crashed
  retry      the same question came back within 2 minutes after an answer FRIDAY thought was fine: that answer
             did not do the job. (A re-ask after an error or give-up is not counted again: the failure already was.)
  eval_fail  1 answer in 20 is checked online; this one failed the check
  ok         everything else
"""
import hashlib
import os
import random
import secrets
import threading
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout

from friday import switch
from friday.logsetup import get_logger
from friday.models import ModelError, build_models
from friday.store import MetricsStore

_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="model")


def evaluate(answer):
    """The online check for the 1-in-20 sample: does this answer look like a working one? A made-up stand-in for the
    real check (OPS.md says so): not empty, not an echo of an error, not absurdly long."""
    text = (answer or "").strip()
    if len(text) < 2 or len(text) > 8000:
        return False
    return not any(marker in text for marker in ("Traceback (most recent call last)", "[ERROR]", "As an AI language model"))


class Friday:
    def __init__(self, settings, models=None, clock=time.time, rng=None):
        self.settings = settings
        self.models = models or build_models(settings)
        self.clock = clock
        self.rng = rng or random.Random()
        self.store = MetricsStore(settings.metrics_path)
        self.log = get_logger(settings.app_log_path)
        self._recent = {}              # qid -> when it was last asked (only needs 2 minutes of memory)
        self._lock = threading.Lock()
        self._salt = None

    # -- the question's pseudonym -------------------------------------------------------------------------------
    def _get_salt(self):
        if self._salt is None:
            path = self.settings.salt_path
            if os.path.exists(path):
                self._salt = open(path, encoding="utf-8").read().strip()
            else:
                self._salt = secrets.token_hex(16)
                os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
                with open(path, "w", encoding="utf-8") as f:
                    f.write(self._salt)
        return self._salt

    def qid(self, question, user=""):
        text = " ".join(question.lower().split())
        return hashlib.sha256(f"{self._get_salt()}|{user}|{text}".encode()).hexdigest()[:12]

    def _previous(self, qid, now):
        """The final status of this question's last ask within the retry window, or None."""
        with self._lock:
            for key in [k for k, (t, _s) in self._recent.items() if now - t > self.settings.retry_window_s]:
                del self._recent[key]
            return self._recent.get(qid, (None, None))[1]

    def _remember(self, qid, now, status):
        with self._lock:
            self._recent[qid] = (now, status)

    # -- one question -------------------------------------------------------------------------------------------
    def ask(self, question, user=""):
        """Returns {"status", "answer", "model", "latency_ms"}; the row is already written when this returns."""
        now = self.clock()
        qid = self.qid(question, user)
        which = switch.get_active(self.settings.switch_path)
        model = self.models[which]
        started = time.perf_counter()
        status, answer, detail, eval_result = "ok", "", "", None
        called = "primary" if which == "primary" else "backup"
        future = _POOL.submit(model.ask, question, self.settings.request_timeout_s)
        try:
            answer = future.result(timeout=self.settings.request_timeout_s)
        except FutureTimeout:
            status, detail = "giveup", f"no answer within {self.settings.request_timeout_s:g} s"
        except ModelError as exc:
            status, detail = "error", f"{exc.kind}: {exc}"
        except Exception as exc:  # a crash inside FRIDAY: counted, never allowed to take the server down
            status, detail = "error", f"crash {type(exc).__name__}: {exc}"
        latency_ms = (time.perf_counter() - started) * 1000
        previous = self._previous(qid, now)
        if status == "ok":
            if previous == "ok":
                status, detail = "retry", "same question again within 2 minutes"
            elif self.rng.random() < 1 / self.settings.eval_every:
                eval_result = "pass" if evaluate(answer) else "fail"
                if eval_result == "fail":
                    status, detail = "eval_fail", "online check failed"
        self._remember(qid, now, status)
        row = self.store.append({"time": now, "status": status, "latency_ms": latency_ms, "model": called,
                                 "qid": qid, "eval": eval_result, "detail": detail})
        self.log.info("ask status=%s model=%s latency_ms=%d qid=%s question_chars=%d %s", row["status"], called,
                      row["latency_ms"], qid, len(question), row.get("detail", ""))
        return {"status": status, "answer": answer if status in ("ok", "retry", "eval_fail") else "",
                "model": called, "latency_ms": row["latency_ms"], "detail": row.get("detail", "")}
