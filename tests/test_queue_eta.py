"""
Offline tests for the queue ETA estimate.

The QueueService learns per-category generation durations (image/video/
narration/...) from completed items and estimates the remaining time for
pending items from the median of that history, adjusted for per-engine
concurrency. History is persisted in queue_state.json so it survives
restarts and 'Clear Completed'.
"""
from datetime import datetime, timedelta

import pytest

from web_ui.backend.models.queue import QueueItem, QueueItemStatus, GenerationType
from web_ui.backend.services.queue_service import QueueService


@pytest.fixture
def svc(tmp_path):
    """QueueService with an isolated persistence file."""
    return QueueService(persistence_path=str(tmp_path / "queue_state.json"))


_item_seq = {"n": 0}


def _item(generation_type: GenerationType, status: str = "queued", progress: int = 0,
          **extra) -> QueueItem:
    _item_seq["n"] += 1
    item = QueueItem(
        item_id=f"q_{_item_seq['n']}_{generation_type.value}",
        project_id="proj",
        generation_type=generation_type,
        **extra,
    )
    item.status = QueueItemStatus(status)
    item.progress = progress
    if status == "active":
        item.started_at = datetime.utcnow()
    return item


def _inject_history(svc: QueueService, history: dict):
    svc._generation_history = history


def test_eta_absent_without_pending_items(svc):
    _inject_history(svc, {"video": [500.0]})
    svc._queue = [_item(GenerationType.VIDEO, status="completed")]
    assert svc.get_statistics().eta is None


def test_eta_empty_when_no_history(svc):
    svc._queue = [_item(GenerationType.VIDEO), _item(GenerationType.IMAGE)]
    eta = svc.get_eta()
    assert eta.estimated_seconds == 0
    assert not eta.has_history
    assert eta.unestimated == 2
    assert eta.breakdown == []


def test_eta_uses_median_per_category(svc):
    # Video median of [600, 400] = 500s; image median of [30, 50, 40] = 40s
    _inject_history(svc, {"video": [600.0, 400.0], "image": [30.0, 50.0, 40.0]})
    svc._queue = [
        _item(GenerationType.VIDEO),
        _item(GenerationType.VIDEO),
        _item(GenerationType.IMAGE),
        _item(GenerationType.NARRATION),  # no narration history yet
    ]
    eta = svc.get_eta()

    assert eta.unestimated == 1
    by_cat = {b.category: b for b in eta.breakdown}
    assert by_cat["video"].count == 2
    assert by_cat["video"].avg_seconds == pytest.approx(500.0)
    assert by_cat["image"].count == 1
    assert by_cat["image"].avg_seconds == pytest.approx(40.0)
    # Both engines are comfyui (limit 1 by default): sequential sum
    assert eta.estimated_seconds == pytest.approx(1040.0)


def test_eta_adjusts_for_engine_concurrency(svc, monkeypatch):
    _inject_history(svc, {"video": [500.0, 500.0], "image": [40.0]})
    monkeypatch.setattr("config.CONCURRENT_GENERATION_LIMITS",
                        {"comfyui": 2, "gemini": 2, "default": 1})
    svc._queue = [
        _item(GenerationType.VIDEO),
        _item(GenerationType.VIDEO),
        _item(GenerationType.IMAGE, image_mode="gemini"),
    ]
    eta = svc.get_eta()

    # 2 videos in parallel (comfyui limit 2) -> 500s; 1 image on gemini -> 40s
    assert eta.estimated_seconds == pytest.approx(540.0)


def test_active_item_scaled_by_progress(svc):
    _inject_history(svc, {"video": [500.0]})
    active = _item(GenerationType.VIDEO, status="active", progress=50)
    svc._queue = [active]
    eta = svc.get_eta()
    assert eta.estimated_seconds == pytest.approx(250.0)


def test_history_recorded_on_completion(svc):
    item = _item(GenerationType.VIDEO)
    item.started_at = datetime.utcnow() - timedelta(seconds=120)
    svc._queue = [item]
    svc.mark_completed(item.item_id)

    assert svc._generation_history["video"], "completion should record a duration"
    sample = svc._generation_history["video"][0]
    assert 119 <= sample <= 121

    # A pending item of the same type can now be estimated
    svc._queue = [_item(GenerationType.VIDEO)]
    stats = svc.get_statistics()
    assert stats.eta is not None and stats.eta.has_history


def test_unreasonable_durations_not_recorded(svc):
    item = _item(GenerationType.VIDEO)
    item.started_at = datetime.utcnow() - timedelta(hours=10)  # suspended machine
    svc._queue = [item]
    svc.mark_completed(item.item_id)
    assert svc._generation_history == {}

    # Negative duration (clock skew: started_at in the future)
    skew = _item(GenerationType.IMAGE)
    skew.started_at = datetime.utcnow() + timedelta(seconds=5)
    svc._queue = [skew]
    svc.mark_completed(skew.item_id)
    assert svc._generation_history == {}


def test_history_persisted_and_reloaded(tmp_path):
    path = str(tmp_path / "queue_state.json")
    svc = QueueService(persistence_path=path)
    item = _item(GenerationType.IMAGE)
    item.started_at = datetime.utcnow() - timedelta(seconds=30)
    svc._queue = [item]
    svc.mark_completed(item.item_id)
    svc._save_queue()

    reloaded = QueueService(persistence_path=path)
    assert reloaded._generation_history.get("image"), "history must survive restarts"


def test_history_capped_per_category(svc):
    svc._generation_history = {"video": [float(i + 1) for i in range(30)]}
    item = _item(GenerationType.VIDEO)
    item.started_at = datetime.utcnow() - timedelta(seconds=999)
    svc._queue = [item]
    svc.mark_completed(item.item_id)

    samples = svc._generation_history["video"]
    assert len(samples) == QueueService.HISTORY_MAX_SAMPLES
    assert samples[-1] == pytest.approx(999.0)
    assert samples[0] == pytest.approx(12.0)  # oldest samples dropped
