"""
Offline tests for cancel-all → requeue flow.

Regression: requeueing a cancelled/failed item kept the stale ComfyUI prompt
id, and the Deep Resume check treated the cancelled render's ERROR entry in
ComfyUI history as 'still active' — re-attaching to it and instantly failing
the item again (first requeued item fails, queue moves on to the next).
"""
from datetime import datetime
from unittest.mock import patch

import pytest

from core.comfy_client import is_prompt_reattachable
from web_ui.backend.models.queue import QueueItem, QueueItemStatus, GenerationType
from web_ui.backend.services.queue_service import QueueService


_item_seq = {"n": 0}


def _item(status: str = "cancelled", **extra) -> QueueItem:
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


@pytest.fixture
def svc(tmp_path):
    return QueueService(persistence_path=str(tmp_path / "queue_state.json"))


def test_requeue_clears_stale_comfy_prompt_id(svc):
    item = _item("cancelled", comfyui_prompt_id="dead-prompt-id")
    svc.add_items([item])

    assert svc.requeue_item(item.item_id) is True
    assert item.status == QueueItemStatus.QUEUED
    assert item.progress == 0
    assert item.error_message is None
    assert item.started_at is None
    assert item.completed_at is None
    assert item.comfyui_prompt_id is None, "stale prompt id must not survive requeue"


def test_requeue_rejects_non_failed_items(svc):
    item = _item("queued")
    svc.add_items([item])
    assert svc.requeue_item(item.item_id) is False


class _Resp:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def _history_entry(status_str="success", outputs=True):
    return {
        "status": {"status_str": status_str, "completed": status_str == "success"},
        "outputs": {"9": {"filename": "out.mp4"}} if outputs else {},
    }


def _patch_http(history=None, running=None, pending=None):
    """Patch comfy_client.http_session with canned history/queue responses."""
    queue_payload = {"queue_running": running or [], "queue_pending": pending or []}

    def fake_get(url, timeout=None):
        if "/history/" in url:
            return _Resp(200, history or {})
        if url.endswith("/queue"):
            return _Resp(200, queue_payload)
        return _Resp(404)

    return patch("core.comfy_client.http_session")


def test_reattachable_history_success():
    with patch("core.comfy_client.http_session") as m:
        m.get.return_value = _Resp(200, {"p1": _history_entry("success")})
        assert is_prompt_reattachable("p1") is True


def test_not_reattachable_history_error():
    """A cancelled/failed render sits in history with error status."""
    with patch("core.comfy_client.http_session") as m:
        m.get.return_value = _Resp(200, {"p1": _history_entry("error")})
        assert is_prompt_reattachable("p1") is False


def test_not_reattachable_history_success_without_outputs():
    with patch("core.comfy_client.http_session") as m:
        m.get.return_value = _Resp(200, {"p1": _history_entry("success", outputs=False)})
        assert is_prompt_reattachable("p1") is False


def test_reattachable_running_in_queue():
    with patch("core.comfy_client.http_session") as m:
        m.get.return_value = _Resp(200, {})  # not in history
        m.get.side_effect = None
        # First call → history empty; second call → queue with the prompt running
        m.get.side_effect = lambda url, timeout=None: (
            _Resp(200, {}) if "/history/" in url
            else _Resp(200, {"queue_running": [[1, "p2"]], "queue_pending": []})
        )
        assert is_prompt_reattachable("p2") is True


def test_not_reattachable_gone():
    with patch("core.comfy_client.http_session") as m:
        m.get.return_value = _Resp(200, {"queue_running": [], "queue_pending": []})
        assert is_prompt_reattachable("p3") is False
