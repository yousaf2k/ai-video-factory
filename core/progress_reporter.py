"""Progress hooks for LLM-driven story, scene and shot generation.

Core code reports stage starts, streamed characters and finished batches
through the reporter bound to the current thread. The web backend binds a
live reporter for the duration of a run (``bound``); with nothing bound every
call is a no-op, so offline use and unit tests are unaffected.

Bindings are per thread. A worker pool that fans batches out captures
``current()`` before submitting work and reports through the captured object.
"""
import contextlib
import threading


class _NullReporter:
    """Default reporter: accepts every call and does nothing."""

    def stage(self, name):
        pass

    def chars(self, count):
        pass

    def set_units(self, total):
        pass

    def unit_done(self, count=1):
        pass


_NULL = _NullReporter()
_local = threading.local()


def current():
    """The reporter bound to this thread (a no-op one when none is bound)."""
    return getattr(_local, "reporter", None) or _NULL


@contextlib.contextmanager
def bound(reporter):
    """Bind ``reporter`` to this thread for the duration of the block."""
    previous = getattr(_local, "reporter", None)
    _local.reporter = reporter
    try:
        yield reporter
    finally:
        _local.reporter = previous
