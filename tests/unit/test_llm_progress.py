"""Offline unit tests: live progress + ETA for LLM story/scene/shot runs."""
import threading
import time

import pytest

from core import progress_reporter
from web_ui.backend.services import llm_progress
from web_ui.backend.services.llm_progress import LLMProgressRun, get_state, run_with_progress


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """No WebSocket clients and a fresh in-memory state per test."""
    sent = []
    monkeypatch.setattr(llm_progress.manager, "broadcast_sync",
                        lambda pid, msg: sent.append(dict(msg)))
    monkeypatch.setattr(llm_progress, "_states", {})
    monkeypatch.setattr(llm_progress, "_history", {})
    return sent


def test_idle_when_nothing_ran():
    assert get_state("p-none") == {"status": "idle", "project_id": "p-none"}


def test_unbound_reporter_is_a_noop():
    # Core code calls the reporter unconditionally; with no run bound it must do nothing
    progress_reporter.current().stage("Scenes")
    progress_reporter.current().chars(500)
    progress_reporter.current().set_units(3)
    progress_reporter.current().unit_done()


def test_batches_drive_percent_and_eta(_isolate):
    run = LLMProgressRun("p1", "shots", ["Shots"])
    run.stage("Shots")
    run.set_units(4)
    run.unit_done()
    snap = run.snapshot()
    assert snap["status"] == "running"
    assert snap["stage"] == "Shots"
    assert snap["percent"] == pytest.approx(25.0, abs=0.1)
    assert snap["detail"] == "1 of 4 batches"
    assert snap["eta_seconds"] is not None and snap["eta_seconds"] >= 0

    run.unit_done(3)
    run.finish()
    done = get_state("p1")
    assert done["status"] == "completed"
    assert done["percent"] == 100.0
    assert done["eta_seconds"] == 0.0


def test_stages_advance_overall_percent_and_are_listed():
    run = LLMProgressRun("p2", "story", ["Master script", "Scenes"])
    run.stage("Master script")
    run.chars(300)
    snap = run.snapshot()
    assert snap["stage_index"] == 1 and snap["stage_count"] == 2
    assert 0 < snap["percent"] < 50

    run.stage("Scenes")
    snap = run.snapshot()
    assert snap["stage_index"] == 2
    assert snap["percent"] >= 50  # first stage counts as done


def test_stage_chars_rate_gives_a_finite_eta_and_history_is_remembered():
    run = LLMProgressRun("p3", "scenes", ["Scenes"])
    run.stage("Scenes")
    run.chars(4000)
    time.sleep(0.05)
    snap = run.snapshot()
    assert snap["eta_seconds"] is not None
    assert snap["stage_percent"] > 0
    run.finish()
    # The finished stage's length is now the expectation for the next run
    assert llm_progress._history["p3"]["Scenes"]["chars"] == 4000


def test_failed_run_reports_error_and_is_marked_failed():
    run = LLMProgressRun("p4", "script", ["Master script"])
    run.stage("Master script")
    run.finish(error="boom")
    state = get_state("p4")
    assert state["status"] == "failed"
    assert state["error"] == "boom"


def test_run_with_progress_binds_the_reporter_for_the_call(_isolate):
    seen = {}

    def fake_stage_work(x):
        seen["reporter"] = progress_reporter.current()
        progress_reporter.current().stage("Scenes")
        progress_reporter.current().chars(1000)
        return x * 2

    assert run_with_progress("p5", "scenes", ["Scenes"], fake_stage_work, 21) == 42
    assert isinstance(seen["reporter"], LLMProgressRun)
    assert get_state("p5")["status"] == "completed"
    # The binding does not leak to other calls on this thread
    assert progress_reporter.current() is not seen["reporter"]


def test_run_with_progress_reports_failure_and_reraises(_isolate):
    def boom():
        raise ValueError("model returned nothing")

    with pytest.raises(ValueError):
        run_with_progress("p6", "shots", ["Shots"], boom)
    assert get_state("p6")["status"] == "failed"


def test_worker_threads_report_through_the_captured_reporter(_isolate):
    run = LLMProgressRun("p7", "shots", ["Shots"])
    run.stage("Shots")
    run.set_units(6)
    reporter = progress_reporter.current  # captured-style use from pool workers

    with progress_reporter.bound(run):
        captured = reporter()
    threads = [threading.Thread(target=captured.unit_done) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    snap = run.snapshot()
    assert snap["stage_percent"] == 100.0  # all six batches counted, none lost to races
    assert snap["detail"] == "6 of 6 batches"


def test_broadcasts_use_the_llm_progress_message_type(_isolate):
    run = LLMProgressRun("p8", "shots", ["Shots"])
    run.stage("Shots")
    assert _isolate and _isolate[-1]["type"] == "llm_progress"
    assert _isolate[-1]["project_id"] == "p8"
