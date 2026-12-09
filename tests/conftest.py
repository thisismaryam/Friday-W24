"""Shared test helpers. Every test that writes anything writes under pytest's tmp_path, never the repo, and none
uses the network (the pretend model answers in-process)."""
import pytest

from friday.settings import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(data_dir=str(tmp_path / "data"), alerts_path=str(tmp_path / "ALERTS.md"),
                    request_timeout_s=2, eval_every=20)
