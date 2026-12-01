"""
Keep-awake service - prevents the OS from going to sleep while the queue
has items queued or actively generating.

Windows: periodically refreshes SetThreadExecutionState(ES_CONTINUOUS |
ES_SYSTEM_REQUIRED). The state is per-thread in Windows, so a one-shot call
from a short-lived thread stops applying once that thread exits — hence the
dedicated daemon thread refreshing it at a fixed interval. The wake Event
applies state changes immediately instead of waiting for the next tick.

Other platforms: no-op (Linux/macOS server hosts are expected to manage
their own power settings).
"""
import logging
import sys
import threading
import time

logger = logging.getLogger(__name__)

# Windows EXECUTION_STATE flags
ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001

# Windows resets idle timers on every SetThreadExecutionState call, so a
# periodic refresh keeps the request alive independent of thread lifecycles
_REFRESH_SECONDS = 60


class KeepAwake:
    """Thread-safe switch that keeps the OS awake while enabled."""

    def __init__(self):
        self._lock = threading.Lock()
        self._enabled = False
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    def set_enabled(self, enabled: bool):
        """Enable/disable the keep-awake request (idempotent)."""
        with self._lock:
            changed = self._enabled != bool(enabled)
            self._enabled = bool(enabled)
            if self._enabled and self._thread is None:
                self._thread = threading.Thread(
                    target=self._run, name="keep-awake", daemon=True
                )
                self._thread.start()
            if changed:
                # Wake the loop only on real transitions; redundant calls with
                # the same state must not cause duplicate platform calls
                self._wake.set()

    def is_enabled(self) -> bool:
        with self._lock:
            return self._enabled

    def _apply(self, enabled: bool):
        """Platform call. Windows only; other platforms are a no-op."""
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
                    enabled = self._enabled
                try:
                    self._apply(enabled)
                except Exception as e:
                    logger.warning(f"Could not apply execution state: {e}")
                if not enabled:
                    # Stop the thread when disabled; a later enable restarts it
                    with self._lock:
                        if not self._enabled:
                            self._thread = None
                            logger.info("Keep-awake thread stopped")
                            return
        finally:
            with self._lock:
                self._thread = None


# Global singleton shared by the queue service
keep_awake = KeepAwake()
