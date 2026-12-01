"""
Offline regression test: the ComfyUI WebSocket progress listener must survive
binary frames (latent previews) and still deliver JSON progress to callbacks.

Before the fix, a binary preview frame raised inside json.loads, killed the
whole WS listener, and silently degraded every generation to polling — which
reports no intermediate progress (queue bars stuck at 0% until completion).
"""
import asyncio
import json
from unittest.mock import patch

import pytest

from core.comfy_client import async_wait_for_prompt_completion_with_progress


class _FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


class _FakeWebSocket:
    """Yields a scripted sequence of frames, then blocks."""

    def __init__(self, frames):
        self._frames = list(frames)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def recv(self):
        if self._frames:
            return self._frames.pop(0)
        await asyncio.sleep(3600)  # keep the listener waiting


def test_listener_survives_binary_frames_and_reports_progress():
    asyncio.run(_run_listener_test())


async def _run_listener_test():
    pid = "test-prompt-1"
    frames = [
        b"\x01binary-preview-frame",                                   # must be skipped
        json.dumps({"type": "progress",
                    "data": {"prompt_id": pid, "value": 40, "max": 100}}),
        json.dumps({"type": "executing",
                    "data": {"prompt_id": pid, "node": None}}),        # finished signal
    ]

    calls = []

    def on_progress(current, total):
        calls.append((current, total))

    fake_wait = patch(
        "core.comfy_client.wait_for_prompt_completion",
        side_effect=lambda prompt_id, timeout=10: {"success": True, "outputs": []},
    )

    with patch("core.comfy_client.http_session") as mock_http, \
         patch("websockets.connect", return_value=_FakeWebSocket(frames)), \
         fake_wait:
        # History checks must not find the prompt early (so the WS path runs)
        mock_http.get.return_value = _FakeResponse(status_code=404)

        result = await asyncio.wait_for(
            async_wait_for_prompt_completion_with_progress(pid, progress_callback=on_progress, timeout=30),
            timeout=10,
        )

    assert result.get("success") is True
    assert (40, 100) in calls, "progress callback must receive WS progress despite binary frames"
    assert calls[-1] == (100, 100), "completion must be reported as 100%"
