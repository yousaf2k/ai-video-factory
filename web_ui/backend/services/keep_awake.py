"""Compatibility shim — the implementation lives in core.keep_awake so the
pipeline (LLM calls, shot planning) can hold the same keep-awake request as
the queue service without a web_ui -> core layering inversion.

This module re-exports everything the queue service and its tests use; the
singleton is the exact same object the pipeline guards hold, so the queue's
manual switch and refcounted pipeline holds cannot clobber each other.
"""

from core.keep_awake import (  # noqa: F401
    ES_CONTINUOUS,
    ES_SYSTEM_REQUIRED,
    KeepAwake,
    keep_awake,
)
