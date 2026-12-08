"""
ComfyUI server registry — the ComfyUI instances behind the generation queue.

A server is one ComfyUI instance: its URL plus, when it runs on this machine,
its local input/output directories. The queue routes every ComfyUI generation
to a server that is enabled, configured for the generation's asset type,
online, and has a free concurrency slot — so several ComfyUI machines render
in parallel, the same way the GeminiWeb / Flow pools do.

Storage:
- comfyui_servers.json (project root, next to .env) holds the extra servers
  and — for the default server — its name, enabled flag and asset types.
- The default server's URL, directories and concurrency stay in .env
  (COMFY_URL, COMFY_OUTPUT_DIR, COMFY_INPUT_DIR, CONCURRENT_COMFYUI_LIMIT).
  It is the single-server setup that predates this registry: unbound
  callers read it directly, and the queue uses it whenever no server has
  been bound explicitly.

The queue binds the selected server for the duration of an item (bind /
use_server); core.comfy_client resolves every URL and directory through
current_server(), so unbound callers keep hitting the default server.
"""
import contextvars
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import requests

import config
from core.json_atomic import read_json, update_json
from core.logger_config import get_logger

logger = get_logger(__name__)

SERVERS_FILENAME = "comfyui_servers.json"
DEFAULT_SERVER_ID = "default"
_FILE_VERSION = 1
MAX_CONCURRENT_CAP = 64

# What a server is allowed to generate. "all" also covers types added later.
ASSET_ALL = "all"
ASSET_IMAGE = "image"
ASSET_VIDEO = "video"
ASSET_AUDIO = "audio"          # sound FX + ComfyUI TTS
ASSET_BACKGROUND = "background"
ASSET_MUSIC = "music"
ASSET_TYPES = (ASSET_ALL, ASSET_IMAGE, ASSET_VIDEO, ASSET_AUDIO, ASSET_BACKGROUND, ASSET_MUSIC)

# asset type -> (label, what it covers) for the Configuration page
ASSET_TYPE_INFO = {
    ASSET_ALL: ("All", "Generate everything on this server"),
    ASSET_IMAGE: ("Images", "Shot images, character / prop reference sheets, thumbnails, asset images"),
    ASSET_VIDEO: ("Video", "Shot videos (i2v / r2v / FLFI2V) and asset videos"),
    ASSET_AUDIO: ("Audio", "Sound FX and ComfyUI TTS narration"),
    ASSET_BACKGROUND: ("Backgrounds", "Scene background sheets"),
    ASSET_MUSIC: ("Music", "Scene and shot music"),
}

# Generation type value -> asset type it needs (core never imports the web
# UI's GenerationType enum, so the mapping is by value). Kinds ComfyUI never
# renders (edge-tts / ElevenLabs narration) are simply absent.
_GENERATION_ASSET_TYPES = {
    "image": ASSET_IMAGE, "then_image": ASSET_IMAGE, "now_image": ASSET_IMAGE,
    "character_image": ASSET_IMAGE, "prop_image": ASSET_IMAGE,
    "thumbnail": ASSET_IMAGE, "asset_image": ASSET_IMAGE,
    "video": ASSET_VIDEO, "meeting_video": ASSET_VIDEO,
    "departure_video": ASSET_VIDEO, "asset_video": ASSET_VIDEO,
    "background": ASSET_BACKGROUND,
    "soundfx": ASSET_AUDIO, "narration": ASSET_AUDIO,
    "music": ASSET_MUSIC,
}

HEALTH_TTL = 5.0          # seconds a health probe stays valid
OFFLINE_COOLDOWN = 15.0   # seconds a server is skipped after a dropped connection
PROBE_TIMEOUT = 3.0       # seconds to wait for /system_stats and /queue

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

_http = requests.Session()


class ServerAlreadyExists(ValueError):
    """Another server is already configured with the same URL."""


def asset_type_for(generation_type) -> Optional[str]:
    """Asset type a generation kind needs from a server, or None when ComfyUI
    never renders that kind."""
    value = getattr(generation_type, "value", generation_type)
    return _GENERATION_ASSET_TYPES.get(str(value).lower())


@dataclass
class ComfyUIServer:
    """One ComfyUI instance and how the queue may use it."""
    id: str
    name: str
    url: str = ""
    enabled: bool = True
    max_concurrent: int = 1
    asset_types: List[str] = field(default_factory=lambda: [ASSET_ALL])
    output_dir: str = ""      # "" = auto-detect from the server
    input_dir: str = ""       # "" = auto-detect from the server
    is_default: bool = False

    def handles(self, asset_type: Optional[str]) -> bool:
        """True when this server may generate the given asset type."""
        if ASSET_ALL in self.asset_types:
            return True
        return asset_type is not None and asset_type in self.asset_types

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "url": self.url,
            "enabled": self.enabled,
            "max_concurrent": self.max_concurrent,
            "asset_types": list(self.asset_types),
            "output_dir": self.output_dir,
            "input_dir": self.input_dir,
            "is_default": self.is_default,
        }


# --------------------------------------------------------------------------
# Store: comfyui_servers.json + the env-backed default server
# --------------------------------------------------------------------------

_lock = threading.RLock()
_cache: Optional[dict] = None
_cache_sig = None
_warned_corrupt = False


def servers_file_path() -> str:
    return os.path.join(getattr(config, "PROJECT_ROOT", os.getcwd()), SERVERS_FILENAME)


def _read_store() -> dict:
    """Parsed comfyui_servers.json as {"version", "servers": [...]}. A missing
    or malformed file degrades to no servers (the env-backed default still
    applies). Re-reads only when the file's mtime+size changes."""
    global _cache, _cache_sig, _warned_corrupt

    path = servers_file_path()
    try:
        stat = os.stat(path)
        sig = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        sig = None

    with _lock:
        if sig is None:
            _cache, _cache_sig = {"servers": []}, None
            return _cache
        if _cache is not None and sig == _cache_sig:
            return _cache

        data = read_json(path, default=None)
        if not isinstance(data, dict) or not isinstance(data.get("servers"), list):
            if not _warned_corrupt:
                logger.warning(f"{SERVERS_FILENAME} at {path} is malformed - ignoring extra ComfyUI servers")
                _warned_corrupt = True
            data = {"servers": []}
        _cache, _cache_sig = data, sig
        return _cache


def _write_store(modify_func) -> None:
    """Locked read-modify-write of the store; drops the read cache."""
    global _cache_sig
    update_json(servers_file_path(), modify_func,
                default={"version": _FILE_VERSION, "servers": []})
    with _lock:
        _cache_sig = None


def _env_comfyui_limit() -> int:
    limits = getattr(config, "CONCURRENT_GENERATION_LIMITS", {}) or {}
    try:
        return max(1, int(limits.get("comfyui", 1)))
    except (TypeError, ValueError):
        return 1


def _default_server() -> ComfyUIServer:
    """The legacy single-server setup, read live from the .env-backed config."""
    url = (getattr(config, "COMFY_URL", "") or "").strip() or "http://127.0.0.1:8188"
    return ComfyUIServer(
        id=DEFAULT_SERVER_ID,
        name="Default",
        url=url.rstrip("/"),
        max_concurrent=_env_comfyui_limit(),
        output_dir=getattr(config, "COMFY_OUTPUT_DIR", "") or "",
        input_dir=getattr(config, "COMFY_INPUT_DIR", "") or "",
        asset_types=[ASSET_ALL],
        is_default=True,
    )


def _stored(server: ComfyUIServer) -> dict:
    """File representation. The default server keeps only the fields that have
    no .env variable; its URL / directories / concurrency live in .env."""
    entry = {
        "id": server.id,
        "name": server.name,
        "enabled": server.enabled,
        "asset_types": list(server.asset_types),
    }
    if not server.is_default:
        entry.update({
            "url": server.url,
            "max_concurrent": server.max_concurrent,
            "output_dir": server.output_dir,
            "input_dir": server.input_dir,
        })
    return entry


def _from_stored(entry: dict) -> Optional[ComfyUIServer]:
    server_id = str(entry.get("id") or "")
    if not _ID_RE.match(server_id):
        logger.warning(f"Ignoring ComfyUI server with invalid id '{server_id}' in {SERVERS_FILENAME}")
        return None
    try:
        url = normalize_url(entry.get("url") or "")
    except ValueError as e:
        logger.warning(f"Ignoring ComfyUI server '{server_id}' ({e})")
        return None
    try:
        max_concurrent = max(1, int(entry.get("max_concurrent") or 1))
    except (TypeError, ValueError):
        max_concurrent = 1
    return ComfyUIServer(
        id=server_id,
        name=str(entry.get("name") or "").strip() or url,
        url=url,
        enabled=bool(entry.get("enabled", True)),
        max_concurrent=max_concurrent,
        asset_types=normalize_asset_types(entry.get("asset_types")),
        output_dir=str(entry.get("output_dir") or "").strip(),
        input_dir=str(entry.get("input_dir") or "").strip(),
    )


def load_servers() -> List[ComfyUIServer]:
    """All servers, the env-backed default first. List order is the routing
    tie-break between equally busy servers."""
    default = _default_server()
    servers = [default]
    for entry in _read_store().get("servers", []):
        if not isinstance(entry, dict):
            continue
        if str(entry.get("id") or "") == DEFAULT_SERVER_ID:
            default.name = str(entry.get("name") or "").strip() or default.name
            default.enabled = bool(entry.get("enabled", True))
            default.asset_types = normalize_asset_types(entry.get("asset_types"))
            continue
        server = _from_stored(entry)
        if server:
            servers.append(server)
    return servers


def get_server(server_id: Optional[str]) -> Optional[ComfyUIServer]:
    if not server_id:
        return None
    for server in load_servers():
        if server.id == server_id:
            return server
    return None


# --------------------------------------------------------------------------
# Validation / normalization
# --------------------------------------------------------------------------

def normalize_url(url: str) -> str:
    """Strip and validate a server URL (http/https, host[:port], no trailing slash)."""
    url = str(url or "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError(f"Invalid ComfyUI URL '{url or ''}' — expected http://host:port")
    return url


def normalize_asset_types(values) -> List[str]:
    """Deduplicated, known asset types; an empty list or one containing "all"
    means the server generates everything."""
    types = []
    for value in values or []:
        value = str(getattr(value, "value", value)).strip().lower()
        if value in ASSET_TYPES and value not in types:
            types.append(value)
    if not types or ASSET_ALL in types:
        return [ASSET_ALL]
    return types


def normalize_max_concurrent(value) -> int:
    try:
        count = int(float(value))
    except (TypeError, ValueError):
        raise ValueError("Concurrent requests must be a whole number")
    if count < 1:
        raise ValueError("Concurrent requests must be at least 1")
    return min(count, MAX_CONCURRENT_CAP)


def _clean_name(name, url: str) -> str:
    name = str(name or "").strip()
    return name[:80] or re.sub(r"^https?://", "", url)


def _ensure_unique_url(url: str, exclude_id: Optional[str] = None) -> None:
    for server in load_servers():
        if server.id != exclude_id and server.url.rstrip("/") == url:
            raise ServerAlreadyExists(f"{url} is already configured as '{server.name}'")


# --------------------------------------------------------------------------
# CRUD
# --------------------------------------------------------------------------

def add_server(data: dict) -> ComfyUIServer:
    """Add a server to the registry. Raises ValueError on invalid input."""
    url = normalize_url(data.get("url"))
    _ensure_unique_url(url)
    server = ComfyUIServer(
        id=f"srv_{uuid.uuid4().hex[:8]}",
        name=_clean_name(data.get("name"), url),
        url=url,
        enabled=bool(data.get("enabled", True)),
        max_concurrent=normalize_max_concurrent(data.get("max_concurrent", 1)),
        asset_types=normalize_asset_types(data.get("asset_types")),
        output_dir=str(data.get("output_dir") or "").strip(),
        input_dir=str(data.get("input_dir") or "").strip(),
    )

    def modify(store):
        store.setdefault("servers", []).append(_stored(server))

    _write_store(modify)
    logger.info(f"Added ComfyUI server '{server.name}' ({server.url}, {server.max_concurrent}x, "
                f"{', '.join(server.asset_types)})")
    return server


def update_server(server_id: str, data: dict) -> Tuple[ComfyUIServer, Dict[str, str]]:
    """Edit a server (partial update: only the keys present in `data` change).

    Returns the updated server and, for the default server only, its
    env-backed fields as {ENV_KEY: value} — the caller persists them to .env
    so everything that reads those settings sees the same server.
    Raises KeyError for an unknown server, ValueError on invalid input.
    """
    current = get_server(server_id)
    if current is None:
        raise KeyError(server_id)

    changes = {key: value for key, value in data.items() if value is not None}
    env_updates: Dict[str, str] = {}

    # Validate everything before touching the store so a rejected value leaves no partial edit
    url = current.url
    if "url" in changes:
        url = normalize_url(changes["url"])
        _ensure_unique_url(url, exclude_id=current.id)
    max_concurrent = current.max_concurrent
    if "max_concurrent" in changes:
        max_concurrent = normalize_max_concurrent(changes["max_concurrent"])
    output_dir = str(changes.get("output_dir", current.output_dir) or "").strip()
    input_dir = str(changes.get("input_dir", current.input_dir) or "").strip()

    updated = ComfyUIServer(
        id=current.id,
        name=_clean_name(changes.get("name", current.name), url),
        url=url,
        enabled=bool(changes.get("enabled", current.enabled)),
        max_concurrent=max_concurrent,
        asset_types=normalize_asset_types(changes.get("asset_types", current.asset_types)),
        output_dir=output_dir,
        input_dir=input_dir,
        is_default=current.is_default,
    )

    if current.is_default:
        if "url" in changes:
            env_updates["COMFY_URL"] = url
        if "output_dir" in changes:
            env_updates["COMFY_OUTPUT_DIR"] = output_dir
        if "input_dir" in changes:
            env_updates["COMFY_INPUT_DIR"] = input_dir
        if "max_concurrent" in changes:
            env_updates["CONCURRENT_COMFYUI_LIMIT"] = str(max_concurrent)

    def modify(store):
        for entry in store.get("servers", []):
            if isinstance(entry, dict) and entry.get("id") == current.id:
                entry.update(_stored(updated))
                return
        # The default server has no stored entry until it is first edited
        store.setdefault("servers", []).append(_stored(updated))

    _write_store(modify)
    logger.info(f"Updated ComfyUI server '{updated.name}' ({updated.url})")
    return updated, env_updates


def delete_server(server_id: str) -> None:
    """Remove a server from the registry. The default server cannot be deleted
    (it is the .env setup) — disable it instead."""
    if server_id == DEFAULT_SERVER_ID:
        raise ValueError("The default server comes from .env (COMFY_URL) and cannot be deleted — disable it instead")
    if get_server(server_id) is None:
        raise KeyError(server_id)

    def modify(store):
        store["servers"] = [e for e in store.get("servers", [])
                            if not (isinstance(e, dict) and e.get("id") == server_id)]

    _write_store(modify)
    forget_server(server_id)
    logger.info(f"Deleted ComfyUI server {server_id}")


def asset_type_catalog() -> List[dict]:
    """Asset types with labels for the UI, "all" first."""
    return [{"value": value, "label": ASSET_TYPE_INFO[value][0], "description": ASSET_TYPE_INFO[value][1]}
            for value in ASSET_TYPES]


# --------------------------------------------------------------------------
# Current server (what core.comfy_client talks to)
# --------------------------------------------------------------------------

_current_server: contextvars.ContextVar[Optional[ComfyUIServer]] = contextvars.ContextVar(
    "comfyui_current_server", default=None)
# Sink that comfy_client.submit() reports freshly submitted prompt ids to, so
# the item being processed learns its own prompt (deep resume after a restart,
# targeted cancel) without every generation path having to pass callbacks.
_prompt_sink: contextvars.ContextVar[Optional[Callable[[str], None]]] = contextvars.ContextVar(
    "comfyui_prompt_sink", default=None)


@dataclass
class ServerBinding:
    """Ongoing bind(): restores both context variables on unbind()."""
    server: contextvars.Token
    sink: contextvars.Token


def current_server() -> ComfyUIServer:
    """Server every ComfyUI call targets: the one bound for this task, else
    the env-backed default (callers that never bound a server)."""
    return _current_server.get() or _default_server()


def bind(server: ComfyUIServer, on_prompt: Optional[Callable[[str], None]] = None) -> ServerBinding:
    """Bind `server` for the current asyncio task / thread and return the
    binding unbind() restores. `on_prompt`, when given, is called with the id
    of every prompt submitted while the binding is active. A task created with
    asyncio.create_task inherits a copy of its creator's context, so the
    binding never leaks to siblings."""
    return ServerBinding(
        server=_current_server.set(server),
        sink=_prompt_sink.set(on_prompt),
    )


def unbind(binding: ServerBinding) -> None:
    for var, token in ((_prompt_sink, binding.sink), (_current_server, binding.server)):
        try:
            var.reset(token)
        except ValueError:
            # The token was created in another context (e.g. a different thread)
            var.set(None)


@contextmanager
def use_server(server: ComfyUIServer, on_prompt: Optional[Callable[[str], None]] = None):
    """`with use_server(s):` — route the block's ComfyUI calls to `server`."""
    binding = bind(server, on_prompt)
    try:
        yield server
    finally:
        unbind(binding)


def report_prompt(prompt_id: Optional[str]) -> None:
    """Called by comfy_client after every submission: hands the prompt id to
    the bound item's tracker, if any. Never raises into the caller."""
    sink = _prompt_sink.get()
    if sink and prompt_id:
        try:
            sink(prompt_id)
        except Exception as e:
            logger.warning(f"ComfyUI prompt tracker failed for {prompt_id}: {e}")


# --------------------------------------------------------------------------
# Pool: concurrency slots, health, routing
# --------------------------------------------------------------------------

_active: Dict[str, int] = {}                 # server_id -> items in flight
_offline_until: Dict[str, float] = {}        # server_id -> monotonic time
_health: Dict[str, Tuple[bool, float]] = {}  # server_id -> (online, checked_at)


def active_count(server_id: str) -> int:
    with _lock:
        return _active.get(server_id, 0)


def free_slots(server: ComfyUIServer) -> int:
    with _lock:
        return max(0, server.max_concurrent - _active.get(server.id, 0))


def release(server_id: str) -> None:
    """Give back the concurrency slot select_server() reserved."""
    with _lock:
        remaining = _active.get(server_id, 1) - 1
        if remaining > 0:
            _active[server_id] = remaining
        else:
            _active.pop(server_id, None)


def forget_server(server_id: str) -> None:
    """Drop all pool state for a removed server."""
    with _lock:
        _active.pop(server_id, None)
        _offline_until.pop(server_id, None)
        _health.pop(server_id, None)


def is_online(server_id: str) -> bool:
    """False while a server sits in an offline window (failed probe or dropped
    connection); never-probed servers count as online until checked."""
    with _lock:
        return _offline_until.get(server_id, 0.0) <= time.monotonic()


def mark_online(server_id: str) -> None:
    with _lock:
        _offline_until.pop(server_id, None)
        _health[server_id] = (True, time.monotonic())


def mark_offline(server_id: str, seconds: float = OFFLINE_COOLDOWN) -> None:
    """Skip this server for `seconds` — a probe failed or a connection dropped."""
    with _lock:
        _offline_until[server_id] = time.monotonic() + seconds
        _health[server_id] = (False, time.monotonic())


def servers_for(asset_type: Optional[str]) -> List[ComfyUIServer]:
    """Enabled servers allowed to generate this asset type, in list order."""
    return [server for server in load_servers() if server.enabled and server.handles(asset_type)]


def select_server(asset_type: Optional[str], prefer_id: Optional[str] = None,
                  force: bool = False) -> Optional[ComfyUIServer]:
    """Reserve a slot on the server an item should run on and return it.

    Picks the least busy enabled server for `asset_type` that is online and
    has a free slot (ties go to list order). `prefer_id` — the server already
    running the item's prompt — wins whenever it has a slot, so items resumed
    after a restart re-attach where they were submitted. `force` ignores the
    free-slot requirement (queue "force start").

    Returns None — and reserves nothing — when no server qualifies; see
    wait_reason() for why.
    """
    with _lock:
        chosen, chosen_free = None, -1
        for server in servers_for(asset_type):
            if not is_online(server.id):
                continue
            free = free_slots(server)
            if not force and free <= 0:
                continue
            if server.id == prefer_id:
                chosen = server
                break
            if free > chosen_free:
                chosen, chosen_free = server, free
        if chosen is not None:
            _active[chosen.id] = _active.get(chosen.id, 0) + 1
        return chosen


def wait_reason(asset_type: Optional[str]) -> Optional[str]:
    """Why select_server() could not place an item of this asset type — None
    when a server has room. Drives the wait log and the queue banner."""
    matching = servers_for(asset_type)
    # "video" -> "Video", "background" -> "Backgrounds", unknown -> "this"
    what = ASSET_TYPE_INFO.get(asset_type, ("",))[0] or "this"
    if not matching:
        return f"no enabled ComfyUI server is configured for {what} generation"
    online = [server for server in matching if is_online(server.id)]
    if not online:
        return f"all ComfyUI servers for {what} are offline"
    if all(free_slots(server) <= 0 for server in online):
        return f"all ComfyUI servers for {what} are busy"
    return None


async def reserve_server(asset_type: Optional[str], poll_interval: float = 1.0):
    """Reserve a slot for an ad-hoc ComfyUI job — one that does not go through
    the queue processor (e.g. library sound generation). Waits while every
    eligible server is busy; raises RuntimeError when none is configured for
    the asset type or all are offline.

    Returns (server, release): call release(server.id) when the job settles.
    """
    import asyncio

    while True:
        server = select_server(asset_type)
        if server is not None:
            return server, release
        reason = wait_reason(asset_type) or "no ComfyUI server is available"
        if "busy" not in reason:
            raise RuntimeError(f"Cannot start generation — {reason}")
        await asyncio.sleep(poll_interval)


def _short_error(exc) -> str:
    """The readable cause of a failed request (requests wraps it several
    layers deep), capped for the UI."""
    text = str(exc)
    caused = re.search(r"Caused by (.*)\)?$", text)
    if caused:
        text = caused.group(1)
    # NewConnectionError('<connection object>: reason') and
    # (NewConnectionError("HTTPConnection(host=..., port=...): reason") — with or
    # without the outer wrapper on this requests / urllib3 version
    text = re.sub(r"^(?:NewConnectionError\(['\"]?)?(?:HTTPConnection\([^)]*\)|<[^>]*>):\s*", "", text)
    return text.rstrip("')\"")[:300]


def _vram_bytes(value) -> Optional[int]:
    """VRAM as bytes. Older ComfyUI builds report MB, current ones bytes."""
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return int(value if value >= 1_000_000 else value * 1024 * 1024)


def probe_server(url: str, timeout: float = PROBE_TIMEOUT) -> dict:
    """Live probe of one ComfyUI instance for the status UI / connection test.
    Never raises; `online` is False with `error` set when unreachable."""
    info = {
        "online": False,
        "error": None,
        "comfyui_version": None,
        "gpus": [],
        "queue_running": 0,
        "queue_pending": 0,
    }
    try:
        url = normalize_url(url)
    except ValueError as e:
        info["error"] = str(e)
        return info

    try:
        response = _http.get(f"{url}/system_stats", timeout=timeout)
        response.raise_for_status()
        stats = response.json()
    except Exception as e:
        info["error"] = _short_error(e)
        return info

    info["online"] = True
    # Current builds nest the OS / version / argv details under "system"
    system = stats.get("system") or {}
    info["comfyui_version"] = stats.get("comfyui_version") or system.get("comfyui_version")
    info["gpus"] = [
        {"name": device.get("name"),
         "vram_total": _vram_bytes(device.get("vram_total")),
         "vram_free": _vram_bytes(device.get("vram_free"))}
        for device in stats.get("devices") or [] if isinstance(device, dict)
    ]

    try:
        response = _http.get(f"{url}/queue", timeout=timeout)
        response.raise_for_status()
        queue = response.json()
        info["queue_running"] = len(queue.get("queue_running") or [])
        info["queue_pending"] = len(queue.get("queue_pending") or [])
    except Exception as e:
        info["error"] = f"Online, but queue status unavailable: {e}"
    return info


def refresh_health(force: bool = False) -> Dict[str, bool]:
    """Probe every enabled server whose last result is stale and return
    {server_id: online} for all of them. Cheap to call on every queue tick:
    a server is probed at most once per HEALTH_TTL."""
    enabled = [server for server in load_servers() if server.enabled]
    now = time.monotonic()
    with _lock:
        stale = [server for server in enabled
                 if force or now - _health.get(server.id, (True, 0.0))[1] >= HEALTH_TTL]

    if stale:
        with ThreadPoolExecutor(max_workers=min(8, len(stale))) as pool:
            results = list(pool.map(lambda server: (server.id, probe_server(server.url)), stale))
        for server_id, info in results:
            if info["online"]:
                mark_online(server_id)
            else:
                # Re-probe after one TTL rather than the long connection-drop cooldown
                mark_offline(server_id, HEALTH_TTL)

    return {server.id: is_online(server.id) for server in enabled}


def server_status() -> List[dict]:
    """Config + live probe + pool counters for every server (Configuration
    page status view). Updates the pool's view of the enabled servers."""
    servers = load_servers()
    if not servers:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(servers))) as pool:
        probes = list(pool.map(lambda server: probe_server(server.url), servers))

    status = []
    for server, info in zip(servers, probes):
        if server.enabled:
            if info["online"]:
                mark_online(server.id)
            else:
                mark_offline(server.id, HEALTH_TTL)
        status.append({**server.to_dict(), **info,
                       "active": active_count(server.id), "capacity": server.max_concurrent})
    return status
