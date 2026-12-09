"""The metrics store and the answer path: what gets written, what never does, and how statuses are decided."""
import json
import random
import time

import pytest

from friday import switch
from friday.models import ModelError, PretendModel
from friday.service import Friday, evaluate
from friday.store import FIELDS, MetricsStore, clean_row

T0 = 1_800_000_000


def make(settings, models=None, rng=None, clock=None):
    clock = clock or (lambda: T0)
    return Friday(settings, models=models or {"primary": PretendModel("primary", settings.fault_path, latency_ms=(1, 2)),
                                              "backup": PretendModel("backup", latency_ms=(1, 2))}, clock=clock, rng=rng)


def rows_of(settings):
    return MetricsStore(settings.metrics_path).read()


def test_a_row_holds_only_the_allowed_fields_and_nothing_personal(tmp_path):
    store = MetricsStore(str(tmp_path / "m.jsonl"))
    row = store.append({"time": T0, "status": "error", "latency_ms": 12.6, "model": "primary", "qid": "abcdef012345xx",
                        "question": "my card is 4242 4242 4242 4242", "answer": "secret", "user": "noor@example.com",
                        "detail": "failed for noor@example.com on 07700 900123 with key=abcdefgh1234"})
    assert set(row) <= set(FIELDS)
    assert row["latency_ms"] == 13 and row["qid"] == "abcdef012345"
    text = (tmp_path / "m.jsonl").read_text()
    for leaked in ("4242", "noor@", "900123", "abcdefgh1234", "question", "answer", "secret"):
        assert leaked not in text, leaked
    assert "[EMAIL]" in text and "[PHONE]" in text and "[SECRET]" in text


def test_detail_is_capped_and_bad_rows_are_refused(tmp_path):
    assert len(clean_row({"time": 1, "status": "error", "detail": "x" * 5000})["detail"]) == 200
    with pytest.raises(ValueError):
        clean_row({"time": 1, "status": "exploded"})
    with pytest.raises(ValueError):
        clean_row({"status": "ok"})


def test_reading_skips_damaged_lines_and_a_missing_file_is_empty(tmp_path):
    path = tmp_path / "m.jsonl"
    assert MetricsStore(str(path)).read() == []
    path.write_text('{"time": 1, "status": "ok"}\nnot json\n{"nope": 1}\n\n{"time": 2, "status": "error"}\n')
    assert [r["time"] for r in MetricsStore(str(path)).read()] == [1, 2]


def test_a_good_answer_writes_one_ok_row_without_the_question(settings):
    f = make(settings, rng=random.Random(1))
    f.rng.random = lambda: 0.99            # never sampled for the online check
    out = f.ask("What is Noor's number? 07700 900123", user="noor@example.com")
    assert out["status"] == "ok" and "pretend answer" in out["answer"]
    (row,) = rows_of(settings)
    assert row["status"] == "ok" and row["model"] == "primary" and row["time"] == T0
    raw = open(settings.metrics_path).read() + open(settings.app_log_path).read()
    assert "Noor" not in raw and "900123" not in raw and "noor@" not in raw


def test_a_down_model_is_an_error_row_and_the_server_survives(settings):
    from friday.ops import set_fault
    set_fault(settings.fault_path, "down")
    out = make(settings).ask("hello")
    assert out["status"] == "error" and out["answer"] == ""
    (row,) = rows_of(settings)
    assert row["status"] == "error" and "down" in row["detail"]


def test_quota_and_crash_are_errors_too(settings):
    from friday.ops import set_fault
    set_fault(settings.fault_path, "quota")
    assert make(settings).ask("hi")["status"] == "error"
    set_fault(settings.fault_path, "ok")
    out = make(settings).ask("trigger !!crash for noor@example.com")
    assert out["status"] == "error"
    assert "noor@" not in open(settings.metrics_path).read()


def test_a_slow_model_past_the_timeout_is_a_giveup(settings):
    from friday.ops import set_fault
    settings.request_timeout_s = 0.1
    set_fault(settings.fault_path, "slow")
    models = {"primary": PretendModel("primary", settings.fault_path, slow_s=0.6), "backup": PretendModel("backup")}
    out = make(settings, models=models).ask("hi")
    assert out["status"] == "giveup"
    (row,) = rows_of(settings)
    assert row["status"] == "giveup" and 90 <= row["latency_ms"] < 500


def test_the_same_question_within_two_minutes_after_an_ok_answer_is_a_retry(settings):
    t = [T0]
    f = make(settings, clock=lambda: t[0])
    f.rng.random = lambda: 0.99
    assert f.ask("what is a p95?")["status"] == "ok"
    t[0] += 90
    assert f.ask("What is a   P95?")["status"] == "retry"      # same question, spaces and capitals do not matter
    t[0] += 130
    assert f.ask("what is a p95?")["status"] == "ok"          # the window is 2 minutes after the LAST ask
    assert [r["status"] for r in rows_of(settings)] == ["ok", "retry", "ok"]


def test_a_reask_after_a_failure_is_not_counted_twice(settings):
    from friday.ops import set_fault
    t = [T0]
    f = make(settings, clock=lambda: t[0])
    f.rng.random = lambda: 0.99
    set_fault(settings.fault_path, "down")
    assert f.ask("same question")["status"] == "error"
    switch.set_active(settings.switch_path, "backup")
    t[0] += 30
    assert f.ask("same question")["status"] == "ok"
    assert [r["status"] for r in rows_of(settings)] == ["error", "ok"]


def test_different_users_asking_the_same_thing_are_different_questions(settings):
    f = make(settings)
    f.rng.random = lambda: 0.99
    assert f.qid("hi", "a") != f.qid("hi", "b")
    assert f.qid("hi", "a") == f.qid("  HI ", "a")


def test_the_online_check_samples_about_one_in_twenty_and_a_bad_answer_fails_it(settings):
    from friday.ops import set_fault
    f = make(settings, rng=random.Random(42))
    for i in range(800):
        f.ask(f"question {i}")
    rows = rows_of(settings)
    sampled = [r for r in rows if r.get("eval")]
    assert 0.025 < len(sampled) / len(rows) < 0.08, len(sampled)
    assert all(r["eval"] == "pass" for r in sampled) and all(r["status"] == "ok" for r in rows)
    # garbage answers fail the check, and then the row is an error
    set_fault(settings.fault_path, "garbage")
    f.rng.random = lambda: 0.0           # always sampled
    out = f.ask("a garbage one")
    assert out["status"] == "eval_fail"
    assert rows_of(settings)[-1]["eval"] == "fail"


def test_evaluate():
    assert evaluate("Paris.") and not evaluate("") and not evaluate("   ") and not evaluate(None)
    assert not evaluate("Traceback (most recent call last): boom") and not evaluate("x" * 9000)


def test_the_backup_switch_changes_which_model_answers_at_once(settings):
    f = make(settings)
    f.rng.random = lambda: 0.99
    assert f.ask("one")["model"] == "primary"
    switch.set_active(settings.switch_path, "backup")
    out = f.ask("two")
    assert out["model"] == "backup" and "backup model" in out["answer"]
    switch.set_active(settings.switch_path, "primary")
    assert f.ask("three")["model"] == "primary"
    assert [r["model"] for r in rows_of(settings)] == ["primary", "backup", "primary"]


def test_switch_defaults_and_validation(tmp_path):
    p = str(tmp_path / "s.json")
    assert switch.get_active(p) == "primary"
    (tmp_path / "s.json").write_text("garbage")
    assert switch.get_active(p) == "primary"
    with pytest.raises(ValueError):
        switch.set_active(p, "other")


def test_the_pretend_primary_can_be_broken_but_the_backup_never_is(settings):
    from friday.ops import set_fault
    set_fault(settings.fault_path, "down")
    with pytest.raises(ModelError):
        PretendModel("primary", settings.fault_path).ask("x", 1)
    assert "backup" in PretendModel("backup", settings.fault_path).ask("x", 1)


def test_the_app_log_is_redacted_even_for_exception_text(settings):
    f = make(settings)
    f.log.info("something went wrong for noor@example.com calling 07700 900123 with api_key=abcdefgh1234")
    try:
        raise RuntimeError("card 4242 4242 4242 4242")
    except RuntimeError:
        f.log.exception("boom")
    text = open(settings.app_log_path).read()
    for leaked in ("noor@", "900123", "abcdefgh1234", "4242 4242"):
        assert leaked not in text
    assert "[EMAIL]" in text and "[CARD]" in text


def test_rows_are_valid_json_lines(settings):
    f = make(settings)
    for i in range(5):
        f.ask(f"q{i}")
    for line in open(settings.metrics_path):
        assert set(json.loads(line)) <= set(FIELDS)
