"""
Offline tests for the queue keep-awake integration.

While items are queued or actively generating, the queue service holds an
OS-level keep-awake request (SetThreadExecutionState on Windows) so the
machine does not sleep mid-generation. The request is released when the
last pending item completes, fails, is cancelled, or is removed — and
re-evaluated on startup from the persisted queue.
"""
import json
import time
from datetime import datetime
from unittest.mock import patch

import pytest

from web_ui.backend.models.queue import QueueItem, QueueItemStatus, GenerationType
from web_ui.backend.services.queue_service import QueueService
from web_ui.backend.services.keep_awake import KeepAwake


_item_seq = {"n": 0}


def _item(status: str = "queued", **extra) -> QueueItem:
    _item_seq["n"] += 1
    item = QueueItem(
        item_id=f"q_{_item_seq['n']}",
        project_id="proj",
        generation_type=GenerationType.VIDEO,
        **extra,
    )
    item.status = QueueItemStatus(status)
    if status == "active":
        item.started_at = datetime.utcnow()
    return item


def _wait_until(predicate, timeout: float = 2.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def _make(tmp_path, persisted: dict = None):
    """QueueService with an isolated file and a fresh instrumented KeepAwake."""
    path = tmp_path / "queue_state.json"
    if persisted is not None:
        path.write_text(json.dumps(persisted))
    ka = KeepAwake()
    with patch.object(ka, "_apply", return_value=None) as apply_mock:
        with patch("web_ui.backend.services.queue_service.keep_awake", ka):
            svc = QueueService(persistence_path=str(path))
            yield svc, ka, apply_mock


@pytest.fixture
def svc(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        yield svc, ka, apply_mock


def _applied(apply_mock, value: bool) -> bool:
    return any(call.args and call.args[0] is value for call in apply_mock.call_args_list)


def test_keep_awake_held_while_queued(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        svc.add_items([_item("queued")])
        assert _wait_until(lambda: ka.is_enabled())
        assert _wait_until(lambda: _applied(apply_mock, True))


def test_keep_awake_held_while_active(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        svc._queue = [_item("active")]
        svc._save_queue()
        assert _wait_until(lambda: ka.is_enabled())


def test_keep_awake_released_on_completed(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        item = _item("queued")
        svc.add_items([item])
        assert _wait_until(lambda: ka.is_enabled())

        item.status = QueueItemStatus.COMPLETED
        svc._save_queue()
        assert _wait_until(lambda: not ka.is_enabled())
        assert _wait_until(lambda: _applied(apply_mock, False))


def test_keep_awake_released_on_failed(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        item = _item("queued")
        svc.add_items([item])
        assert _wait_until(lambda: ka.is_enabled())

        item.status = QueueItemStatus.FAILED
        svc._save_queue()
        assert _wait_until(lambda: not ka.is_enabled())


def test_keep_awake_released_on_cancelled(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        item = _item("queued")
        svc.add_items([item])
        assert _wait_until(lambda: ka.is_enabled())

        item.status = QueueItemStatus.CANCELLED
        svc._save_queue()
        assert _wait_until(lambda: not ka.is_enabled())


def test_keep_awake_idle_with_terminal_items_only(tmp_path):
    for svc, ka, apply_mock in _make(tmp_path):
        svc._queue = [_item("completed"), _item("failed"), _item("cancelled")]
        svc._save_queue()
        time.sleep(0.05)
        assert not ka.is_enabled()
        assert not _applied(apply_mock, True)


def test_keep_awake_restored_from_persisted_queue(tmp_path):
    """A restart with queued items in queue_state.json re-arms keep-awake."""
    persisted = {
        "queue": [
            {
                "item_id": "q_1",
                "project_id": "proj",
                "generation_type": GenerationType.VIDEO,
                "status": QueueItemStatus.QUEUED,
            }
        ],
        "is_paused": False,
    }
    for svc, ka, apply_mock in _make(tmp_path, persisted=persisted):
        assert _wait_until(lambda: ka.is_enabled())


def test_keep_awake_survives_partial_pending(tmp_path):
    """One pending item among finished ones is enough to hold the request."""
    for svc, ka, apply_mock in _make(tmp_path):
        svc._queue = [_item("completed"), _item("completed"), _item("queued")]
        svc._save_queue()
        assert _wait_until(lambda: ka.is_enabled())


def test_set_enabled_is_idempotent():
    """Repeated enable calls apply once; disable applies the clear and stops the thread."""
    ka = KeepAwake()
    with patch.object(ka, "_apply", return_value=None) as apply_mock:
        ka.set_enabled(True)
        ka.set_enabled(True)
        assert _wait_until(lambda: _applied(apply_mock, True))
        calls_true = sum(
            1 for c in apply_mock.call_args_list if c.args and c.args[0] is True
        )
        assert calls_true == 1

        ka.set_enabled(False)
        assert _wait_until(lambda: _applied(apply_mock, False))
        assert _wait_until(lambda: ka._thread is None)
