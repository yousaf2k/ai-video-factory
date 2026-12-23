"""
Keep-awake service - prevents the OS from going to sleep while long pipeline
work is running: queued renders (queue service), LLM calls and shot planning
(pipeline guards).

Two kinds of holders share one request on a single KeepAwake instance:

- a manual switch (set_enabled): the queue service drives it while items are
  queued or actively generating;
- refcounted holds (acquire/release / hold()): pipeline phases hold one for
  their duration, possibly many in parallel and nested (plan_shots wraps
  whole batches while every provider ask() holds one too). The request stays
  active while the switch is on or any hold is outstanding.

Windows: periodically refreshes SetThreadExecutionState(ES_CONTINUOUS |
ES_SYSTEM_REQUIRED). The state is per-thread in Windows, so a one-shot call
from a short-lived thread stops applying once that thread exits — hence the
dedicated daemon thread refreshing it at a fixed interval. The wake Event
applies state changes immediately instead of waiting for the next tick.

Other platforms: no-op (Linux/macOS server hosts are expected to manage
their own power settings). The whole feature can be turned off with
KEEP_SYSTEM_AWAKE=false.
"""
import logging
import sys
import threading
import time
from contextlib import contextmanager

logger = logging.getLogger(__name__)

# Windows EXECUTION_STATE flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

# Windows resets idle timers on every SetThreadExecutionState call, so a
# periodic refresh keeps the request alive independent of thread lifecycles
_REFRESH_SECONDS = 60


def _flag_enabled() -> bool:
    """config.KEEP_SYSTEM_AWAKE master gate (read lazily, default on)."""
    try:
        import config
        return bool(getattr(config, "KEEP_SYSTEM_AWAKE", True))
    except Exception:
        return True


class KeepAwake:
    """Thread-safe switch that keeps the OS awake while any holder is active."""

    def __init__(self):
        self._lock = threading.Lock()
        self._manual = False
        self._holds = 0
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    # -- manual switch (queue service) --------------------------------------

    def set_enabled(self, enabled: bool):
        """Enable/disable the manual keep-awake request (idempotent)."""
        with self._lock:
            new = bool(enabled)
            changed = self._manual != new
            self._manual = new
            if changed:
                # Wake the loop only on real transitions; redundant calls with
                # the same state must not cause duplicate platform calls
                self._ensure_thread_locked()
                self._wake.set()

    def is_enabled(self) -> bool:
        with self._lock:
            return self._active_locked()

    # -- refcounted holds (pipeline phases) ----------------------------------

    def acquire(self):
        with self._lock:
            was_active = self._active_locked()
            self._holds += 1
            if not was_active:
                self._ensure_thread_locked()
                self._wake.set()

    def release(self):
        with self._lock:
            self._holds = max(0, self._holds - 1)
            if not self._active_locked():
                self._wake.set()

    @contextmanager
    def hold(self):
        """Context manager (and decorator) holding one keep-awake reference."""
        self.acquire()
        try:
            yield
        finally:
            self.release()

    # -- internals ------------------------------------------------------------

    def _active_locked(self) -> bool:
        """A request is active while the switch is on or a hold is held."""
        return self._manual or self._holds > 0

    def _ensure_thread_locked(self):
        if self._thread is None:
            self._thread = threading.Thread(
                target=self._run, name="keep-awake", daemon=True
            )
            self._thread.start()

    def _apply(self, enabled: bool):
        """Platform call. Windows only; other platforms are a no-op."""
        if not _flag_enabled():
            return
        if sys.platform != "win32":
            return
        import ctypes
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if enabled else ES_CONTINUOUS
        if not ctypes.windll.kernel32.SetThreadExecutionState(flags):
            logger.warning("SetThreadExecutionState(%s) returned 0", flags)

    def _run(self):
        logger.info("Keep-awake thread started")
        try:
            while True:
                # Wake on a real state transition, or refresh on the timer
                self._wake.wait(_REFRESH_SECONDS)
                self._wake.clear()
                with self._lock:
                    enabled = self._active_locked()
                try:
                    self._apply(enabled)
                except Exception as e:
                    logger.warning(f"Could not apply execution state: {e}")
                if not enabled:
                    # Stop the thread when inactive; a later enable/hold
                    # restarts it
                    with self._lock:
                        if not self._active_locked():
                            self._thread = None
                            logger.info("Keep-awake thread stopped")
                            return
        finally:
            with self._lock:
                self._thread = None


# Global singleton shared by the queue service and the pipeline guards
keep_awake = KeepAwake()


@contextmanager
def keep_system_awake():
    """Hold the keep-awake request while the block runs (decorator-safe).

    Pipeline guards use this: every LLM ask() and the whole shot-planning
    run hold it — nested and in parallel, refcounted on the shared
    singleton. Honours the KEEP_SYSTEM_AWAKE master gate.
    """
    if not _flag_enabled():
        yield
        return
    with keep_awake.hold():
        yield
