"""One place for every knob. Defaults are the numbers written in OPS.md; each can be overridden by an
environment variable (or a .env file, which is gitignored) so tests and the practice incident can use short times."""
import os
from dataclasses import dataclass, field

import alerts


def _load_dotenv():
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()


def _num(name, default, cast=float):
    raw = os.environ.get(name, "")
    try:
        return cast(raw) if raw != "" else default
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: str = "data"
    log_path: str = ""                 # default: <data_dir>/friday.log
    alerts_path: str = "ALERTS.md"
    slo: float = alerts.SLO
    slo_days: int = 7
    retention_days: int = 30
    retention_every_s: float = 86400   # the cleanup runs once a day (and once at start-up)
    check_every_s: float = 300         # the alert checker runs every 5 minutes
    remind_every_s: float = 3600       # a page that keeps firing is written again after an hour
    request_timeout_s: float = 20      # past this the question is a give-up
    retry_window_s: float = 120        # the same question again within 2 minutes is a retry
    eval_every: int = 20               # the online evaluation checks 1 answer in 20
    daily_quota: int = 1000            # the free model's calls per day: an ASSUMPTION, see OPS.md
    latency_warn_ms: int = 5000        # the dashboard calls p95 above this "slow"
    backend: str = "fake"              # "fake" = the pretend model (no network); "live" = the real free model
    ntfy_topic: str = ""               # optional: a free phone notification through ntfy.sh
    extra: dict = field(default_factory=dict)

    @property
    def metrics_path(self):
        return os.path.join(self.data_dir, "metrics.jsonl")

    @property
    def fault_path(self):
        return os.path.join(self.data_dir, "fault.json")

    @property
    def switch_path(self):
        return os.path.join(self.data_dir, "model_switch.json")

    @property
    def state_path(self):
        return os.path.join(self.data_dir, "alert_state.json")

    @property
    def salt_path(self):
        return os.path.join(self.data_dir, "salt.txt")

    @property
    def app_log_path(self):
        return self.log_path or os.path.join(self.data_dir, "friday.log")

    @classmethod
    def from_env(cls):
        _load_dotenv()
        e = os.environ.get
        return cls(
            data_dir=e("FRIDAY_DATA_DIR", "data"),
            log_path=e("FRIDAY_LOG_PATH", ""),
            alerts_path=e("FRIDAY_ALERTS_PATH", "ALERTS.md"),
            retention_days=_num("FRIDAY_RETENTION_DAYS", 30, int),
            retention_every_s=_num("FRIDAY_RETENTION_EVERY_S", 86400),
            check_every_s=_num("FRIDAY_CHECK_EVERY_S", 300),
            remind_every_s=_num("FRIDAY_REMIND_EVERY_S", 3600),
            request_timeout_s=_num("FRIDAY_TIMEOUT_S", 20),
            daily_quota=_num("FRIDAY_DAILY_QUOTA", 1000, int),
            latency_warn_ms=_num("FRIDAY_LATENCY_WARN_MS", 5000, int),
            backend=e("FRIDAY_BACKEND", "fake"),
            ntfy_topic=e("NTFY_TOPIC", ""),
        )
