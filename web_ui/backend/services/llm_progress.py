"""Live progress and ETA for LLM story, scene and shot generation.

A run is a list of named stages (e.g. "Master script" -> "Scenes", or
"Shots"). Each stage reports either batches (shot planning: units done out of
a known total) or streamed characters (a single LLM call, measured against the
length the stage produced last time). The state is pushed to the project's
progress WebSocket as ``{"type": "llm_progress", ...}`` and cached so a page
that loads mid-run can read it from ``GET .../story/llm-progress``.

The ETA is recomputed on every update from the rate observed so far in the
current stage; before any output arrives, the previous run's duration for the
stage (kept in memory for this backend process) is used.
"""
import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from core.progress_reporter import bound
from web_ui.backend.websocket.manager import manager

logger = logging.getLogger(__name__)

# Characters a stage is expected to produce before any history exists.
DEFAULT_STAGE_CHARS = {"Master script": 6000, "Scenes": 14000}
DEFAULT_STAGE_CHARS_OTHER = 8000
# Minimum streamed characters before the char rate is trusted for an ETA.
MIN_CHARS_FOR_RATE = 200
# Throttle for streamed-character updates (stage changes and batches always send).
MIN_EMIT_INTERVAL = 0.5
# Keep a finished run visible to late-joining clients for this long.
FINISHED_TTL = 60.0

_states: Dict[str, Dict[str, Any]] = {}
_history: Dict[str, Dict[str, Dict[str, float]]] = {}
_states_lock = threading.Lock()


class LLMProgressRun:
    """Reporter for one generation run. Implements the core reporter API."""

    def __init__(self, project_id: str, task: str, stages: List[str]):
        self.project_id = project_id
        self.task = task
        self.stages: List[str] = list(stages)
        self._lock = threading.Lock()
        self._started = time.time()
        self._status = "running"
        self._error: Optional[str] = None
        self._stage: Optional[str] = None
        self._stage_started: float = 0.0
        self._stage_chars = 0
        self._units_total = 0
        self._units_done = 0
        self._closed: List[str] = []
        self._timing: Dict[str, Dict[str, float]] = {}
        self._last_emit = 0.0
        self._finished_at: Optional[float] = None

    # ----------------------------------------------------- core reporter API

    def stage(self, name: str) -> None:
        with self._lock:
            if self._stage is not None:
                self._close_stage_locked()
            if name not in self.stages:
                self.stages.append(name)
            self._stage = name
            self._stage_started = time.time()
            self._stage_chars = 0
            self._units_total = 0
            self._units_done = 0
            self._emit_locked(force=True)

    def chars(self, count: int) -> None:
        if count <= 0:
            return
        with self._lock:
            self._stage_chars += count
            self._emit_locked()

    def set_units(self, total: int) -> None:
        with self._lock:
            self._units_total = max(0, int(total))
            self._emit_locked(force=True)

    def unit_done(self, count: int = 1) -> None:
        with self._lock:
            self._units_done += count
            self._emit_locked(force=True)

    # ----------------------------------------------------- lifecycle

    def begin(self) -> None:
        with self._lock:
            self._emit_locked(force=True)

    def finish(self, error: Optional[str] = None) -> None:
        with self._lock:
            if self._stage is not None:
                self._close_stage_locked()
            self._status = "failed" if error else "completed"
            self._error = error
            self._finished_at = time.time()
            for name, timing in self._timing.items():
                _history.setdefault(self.project_id, {})[name] = timing
            self._emit_locked(force=True)

    # ----------------------------------------------------- internals (lock held)

    def _close_stage_locked(self) -> None:
        elapsed = time.time() - self._stage_started
        if self._stage not in self._closed:
            self._closed.append(self._stage)
        if self._stage_chars > 0 or self._units_done > 0:
            self._timing[self._stage] = {
                "chars": float(self._stage_chars),
                "seconds": max(elapsed, 0.001),
            }
        self._stage = None

    def _expected_chars(self, stage: str) -> int:
        remembered = _history.get(self.project_id, {}).get(stage)
        if remembered and remembered.get("chars"):
            return max(int(remembered["chars"]), 1)
        return DEFAULT_STAGE_CHARS.get(stage, DEFAULT_STAGE_CHARS_OTHER)

    def _stage_fraction(self) -> float:
        if self._stage is None:
            return 0.0
        if self._units_total > 0:
            return min(1.0, self._units_done / self._units_total)
        expected = self._expected_chars(self._stage)
        return min(0.95, self._stage_chars / expected)

    def _char_rate(self) -> Optional[float]:
        """Characters per second across the run so far (None until measurable)."""
        total_chars = sum(t["chars"] for t in self._timing.values()) + self._stage_chars
        total_seconds = sum(t["seconds"] for t in self._timing.values())
        if self._stage is not None:
            total_seconds += time.time() - self._stage_started
        if total_chars < MIN_CHARS_FOR_RATE or total_seconds <= 0:
            return None
        return total_chars / total_seconds

    def _eta_locked(self) -> Optional[float]:
        if self._status != "running":
            return 0.0
        remaining = 0.0
        unknown = False
        rate = self._char_rate()

        if self._stage is not None:
            elapsed = time.time() - self._stage_started
            if self._units_total > 0:
                if self._units_done > 0:
                    per_unit = elapsed / self._units_done
                    remaining += per_unit * (self._units_total - self._units_done)
                else:
                    unknown = True
            else:
                expected = self._expected_chars(self._stage)
                if self._stage_chars >= MIN_CHARS_FOR_RATE and elapsed > 0:
                    stage_rate = self._stage_chars / elapsed
                    left = max(expected - self._stage_chars, expected * 0.05)
                    remaining += left / stage_rate
                else:
                    remembered = _history.get(self.project_id, {}).get(self._stage)
                    if remembered:
                        remaining += max(remembered["seconds"] - elapsed, 0.0)
                    else:
                        unknown = True

        for name in self.stages:
            if name in self._closed or name == self._stage:
                continue
            remembered = _history.get(self.project_id, {}).get(name)
            if remembered:
                remaining += remembered["seconds"]
            elif rate:
                remaining += DEFAULT_STAGE_CHARS.get(name, DEFAULT_STAGE_CHARS_OTHER) / rate
            else:
                unknown = True

        return None if unknown else remaining

    def _overall_percent_locked(self) -> float:
        if self._status == "completed":
            return 100.0
        count = max(len(self.stages), 1)
        done = len(self._closed) + self._stage_fraction()
        return round(min(99.9, done / count * 100.0), 1)

    def _describe_locked(self) -> str:
        if self._stage is None:
            return "Starting…"
        if self._units_total > 0:
            return f"{self._units_done} of {self._units_total} batches"
        if self._stage_chars > 0:
            return f"{self._stage_chars:,} characters written"
        return "Waiting for the model to start writing…"

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return self._snapshot_locked()

    def _snapshot_locked(self) -> Dict[str, Any]:
        now = time.time()
        end = self._finished_at or now
        index = self.stages.index(self._stage) + 1 if self._stage in self.stages else 0
        eta = self._eta_locked()
        return {
            "type": "llm_progress",
            "project_id": self.project_id,
            "task": self.task,
            "status": self._status,
            "stage": self._stage,
            "stage_index": index,
            "stage_count": len(self.stages),
            "stages": list(self.stages),
            "percent": self._overall_percent_locked(),
            "stage_percent": round(self._stage_fraction() * 100.0, 1),
            "detail": self._describe_locked() if self._status == "running" else None,
            "elapsed_seconds": round(end - self._started, 1),
            "eta_seconds": None if eta is None else round(eta, 1),
            "error": self._error,
            "updated_at": now,
        }

    def _emit_locked(self, force: bool = False) -> None:
        now = time.time()
        if not force and now - self._last_emit < MIN_EMIT_INTERVAL:
            return
        self._last_emit = now
        snapshot = self._snapshot_locked()
        with _states_lock:
            _states[self.project_id] = snapshot
        try:
            manager.broadcast_sync(self.project_id, snapshot)
        except Exception:
            logger.debug("LLM progress broadcast failed", exc_info=True)


def get_state(project_id: str) -> Dict[str, Any]:
    """Latest progress state for a project (``{"status": "idle"}`` when none is recent)."""
    with _states_lock:
        state = _states.get(project_id)
    if not state:
        return {"status": "idle", "project_id": project_id}
    if state["status"] != "running" and time.time() - state["updated_at"] > FINISHED_TTL:
        return {"status": "idle", "project_id": project_id}
    return dict(state)


def run_with_progress(project_id: str, task: str, stages: List[str],
                      fn: Callable[..., Any], *args, **kwargs) -> Any:
    """Run ``fn`` on the current thread with a live progress reporter bound.

    Call it from a worker thread (``asyncio.to_thread``) so the event loop keeps
    delivering the progress messages while the LLM works.
    """
    run = LLMProgressRun(project_id, task, stages)
    run.begin()
    try:
        with bound(run):
            result = fn(*args, **kwargs)
    except Exception as exc:
        run.finish(error=str(exc) or exc.__class__.__name__)
        raise
    run.finish()
    return result
