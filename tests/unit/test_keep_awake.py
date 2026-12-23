"""
Offline tests for the keep-awake guard (core.keep_awake).

The shared KeepAwake singleton serves two kinds of holders: the queue
service's manual switch and refcounted holds from pipeline phases (every
LLM ask() and the whole shot-planning run). The platform call is mocked —
Windows itself is never contacted.
"""
import threading
import time
from contextlib import contextmanager
from unittest.mock import patch

import pytest

import config
import core.keep_awake as ka_module
from core.keep_awake import KeepAwake, keep_system_awake


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _applied(apply_mock, value: bool) -> bool:
    return any(
        call.args and call.args[0] is value
        for call in apply_mock.call_args_list
    )


def _count_applied(apply_mock, value: bool) -> int:
    return sum(
        1 for call in apply_mock.call_args_list
        if call.args and call.args[0] is value
    )


@contextmanager
def guarded(ka: KeepAwake = None):
    """A KeepAwake (default: a fresh one) with a mocked platform call."""
    ka = ka or KeepAwake()
    with patch.object(ka, "_apply", return_value=None) as apply_mock:
        yield ka, apply_mock


# ---------------------------------------------------------------------------
# Refcounted holds (pipeline phases)
# ---------------------------------------------------------------------------

def test_nested_holds_apply_once_and_clear_together():
    with guarded() as (ka, apply_mock):
        with ka.hold():
            with ka.hold():
                assert _wait_until(lambda: _applied(apply_mock, True))
                assert _count_applied(apply_mock, True) == 1
            # Inner release must not drop the request while outer holds
            assert not _applied(apply_mock, False)
        assert _wait_until(lambda: _applied(apply_mock, False))
        assert _wait_until(lambda: ka._thread is None)


def test_hold_released_on_exception():
    with guarded() as (ka, apply_mock):
        with pytest.raises(RuntimeError):
            with ka.hold():
                raise RuntimeError("boom")
        assert ka._holds == 0
        assert _wait_until(lambda: _applied(apply_mock, False))
        assert _wait_until(lambda: ka._thread is None)


def test_parallel_holds_share_one_request():
    with guarded() as (ka, apply_mock):
        barrier = threading.Barrier(8)

        def worker():
            barrier.wait()
            with ka.hold():
                time.sleep(0.1)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert ka._holds == 0
        assert _wait_until(lambda: _applied(apply_mock, False))
        calls = [c.args[0] for c in apply_mock.call_args_list if c.args]
        assert calls[0] is True
        assert calls[-1] is False
        assert _wait_until(lambda: ka._thread is None)


def test_queue_disable_does_not_clobber_pipeline_hold():
    """The queue's boolean switch and pipeline holds must not fight."""
    with guarded() as (ka, apply_mock):
        ka.set_enabled(True)   # queue has pending items
        assert _wait_until(lambda: _applied(apply_mock, True))

        ka.acquire()           # an LLM call / shot-planning run starts
        ka.set_enabled(False)  # queue drains while the call is running
        time.sleep(0.05)
        assert not _applied(apply_mock, False)
        assert ka.is_enabled()

        ka.release()
        assert _wait_until(lambda: _applied(apply_mock, False))
        assert _wait_until(lambda: ka._thread is None)


# ---------------------------------------------------------------------------
# keep_system_awake() guard + config gate
# ---------------------------------------------------------------------------

def test_keep_system_awake_holds_and_releases(monkeypatch):
    monkeypatch.setattr(config, "KEEP_SYSTEM_AWAKE", True, raising=False)
    with guarded(ka_module.keep_awake) as (ka, apply_mock):
        with keep_system_awake():
            assert ka._holds == 1
            # Assert inside the hold: a hold shorter than the keeper
            # thread's first scheduling may legitimately never observe a
            # platform call at all (both wake-ups collapse into one)
            assert _wait_until(lambda: _applied(apply_mock, True))
            assert not _applied(apply_mock, False)
        assert ka._holds == 0
        assert _wait_until(lambda: _applied(apply_mock, False))


def test_keep_system_awake_disabled_by_config(monkeypatch):
    monkeypatch.setattr(config, "KEEP_SYSTEM_AWAKE", False, raising=False)
    with guarded(ka_module.keep_awake) as (ka, apply_mock):
        with keep_system_awake():
            assert ka._holds == 0
        assert not _applied(apply_mock, True)
        assert _wait_until(lambda: ka._thread is None)


def test_keep_system_awake_works_as_decorator(monkeypatch):
    monkeypatch.setattr(config, "KEEP_SYSTEM_AWAKE", True, raising=False)
    with guarded(ka_module.keep_awake) as (ka, apply_mock):
        @keep_system_awake()
        def work():
            return ka._holds

        assert work() == 1
        assert ka._holds == 0
        assert _wait_until(lambda: ka._thread is None)


# ---------------------------------------------------------------------------
# Pipeline wiring
# ---------------------------------------------------------------------------

def test_llm_ask_is_wrapped_with_keep_awake():
    """get_provider hands out providers whose ask() holds the guard."""
    from core.llm_engine import get_provider
    provider = get_provider("ollama")
    assert "ask" in provider.__dict__
    assert provider.__dict__["ask"].__name__ == "guarded_ask"


def test_plan_shots_holds_keep_awake_for_the_whole_run():
    import core.shot_planner as shot_planner
    assert getattr(shot_planner.plan_shots, "__wrapped__", None) is not None


def test_web_shim_shares_the_pipeline_singleton():
    from web_ui.backend.services.keep_awake import keep_awake as web_keep_awake
    assert web_keep_awake is ka_module.keep_awake
