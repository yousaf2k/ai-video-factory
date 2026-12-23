import requests
import uuid
import time
import shutil
import re
import config
import os
from urllib.parse import quote, urlparse
from core.logger_config import get_logger
from core import comfyui_servers
from core.comfyui_servers import ComfyUIServer, current_server

# Use a project to pool TCP connections and prevent socket exhaustion (WinError 10055)
http_session = requests.Session()

# One stable client id per process, shared by prompt submission AND the WS
# progress listener. Newer ComfyUI builds target executing/progress events to
# the socket of the client that submitted the prompt — a listener with a
# different random id never receives them, leaving every progress bar at 0%.
CLIENT_ID = str(uuid.uuid4())

# Get logger for ComfyUI API operations
logger = get_logger(__name__)

# Resolved directories per server (see _cache_key). The registry may hold
# several ComfyUI instances, each with its own input/output directories; the
# active one is the server bound for the current task (comfyui_servers).
_output_dir_cache = {}
_input_dir_cache = {}

# Files fetched from a remote server's /view endpoint live this long in the
# download cache (callers copy what they need into the project folder)
DOWNLOAD_CACHE_MAX_AGE = 2 * 3600


def current_url() -> str:
    """Base URL (no trailing slash) of the server the current task talks to."""
    return current_server().url


def _cache_key(server: ComfyUIServer) -> str:
    """Identity a server's directory resolution is cached under. Editing the
    URL or a configured directory yields a new key, so it is re-resolved."""
    return f"{server.id}|{server.url}|{server.output_dir}|{server.input_dir}"


def _note_connection_failure(server: ComfyUIServer, exc: Exception) -> None:
    """Take a server that just refused a connection out of rotation for a
    while, so the queue keeps dispatching to the remaining servers."""
    if isinstance(exc, (requests.exceptions.ConnectionError, requests.exceptions.Timeout)):
        logger.warning(f"ComfyUI server '{server.name}' ({server.url}) is unreachable: {exc}")
        comfyui_servers.mark_offline(server.id)


def is_comfyui_running(server: ComfyUIServer = None):
    """Check if ComfyUI is currently running and accessible (the current server
    unless one is passed)."""
    try:
        r = http_session.get(f"{(server or current_server()).url}/system_stats", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def _stats_argv(stats: dict) -> list:
    """Launch arguments from a /system_stats response: nested under "system"
    on current ComfyUI builds, top level on older ones."""
    return (stats.get("system") or {}).get("argv") or stats.get("argv") or []


def _dir_from_argv(argv, flag):
    """Value of a "--<flag> <path>" launch argument in ComfyUI's argv list."""
    for i, arg in enumerate(argv):
        if arg == flag and i + 1 < len(argv):
            return argv[i + 1]
    return None


def _is_local_host(url: str) -> bool:
    """True for a server running on this machine (loopback address). Anything
    else may be on another computer, so this machine's ComfyUI install paths
    must not be assumed for it — a path that exists here says nothing about the
    server. Non-loopback servers use explicitly configured directories, or
    transfer files over HTTP."""
    host = (urlparse(url).hostname or "").lower()
    return host in ("localhost", "::1", "") or host.startswith("127.")


def get_comfyui_output_directory(server: ComfyUIServer = None):
    """
    Get the local path of a server's output directory (the current server
    unless one is passed).

    An explicitly configured directory wins; otherwise it is detected from the
    server's API or well-known install locations, and the result is cached per
    server. For a server on another machine the path does not exist locally —
    its outputs are then fetched over HTTP (see get_output_file_path).

    Returns:
        str: Path to the server's output directory
    """
    server = server or current_server()
    key = _cache_key(server)
    cached = _output_dir_cache.get(key)
    if cached:
        return cached

    def _resolved(path, source):
        _output_dir_cache[key] = path
        logger.info(f"ComfyUI output directory ({server.name}, {source}): {path}")
        return path

    # First, check if it's manually set for this server
    if server.output_dir:
        return _resolved(os.path.normpath(server.output_dir), "config")

    base_url = server.url
    reachable = False  # the server answered at least one API call

    try:
        # Try to get ComfyUI settings - this includes path information
        r = http_session.get(f"{base_url}/settings", timeout=5)

        if r.status_code == 200:
            reachable = True
            settings = r.json()
            logger.debug(f"ComfyUI settings response keys: {list(settings.keys())}")

            # Log the entire settings for debugging (be careful not to log sensitive data)
            logger.debug(f"ComfyUI settings: {settings}")

            # Check for ComfyUI's paths in settings
            # The key might vary depending on ComfyUI version
            possible_keys = ['output_directory', 'outputDir', 'output_dir', 'path_output']

            for key_name in possible_keys:
                if key_name in settings:
                    return _resolved(settings[key_name], f"settings API {key_name}")

    except Exception as e:
        logger.warning(f"Could not get ComfyUI settings from API: {e}")

    try:
        # Alternative: system_stats - a "--output-directory" launch argument,
        # or (custom builds) a paths block
        r = http_session.get(f"{base_url}/system_stats", timeout=5)

        if r.status_code == 200:
            reachable = True
            stats = r.json()
            logger.debug(f"ComfyUI system_stats response: {stats}")

            path = _dir_from_argv(_stats_argv(stats), '--output-directory') \
                or (stats.get('paths') or {}).get('output')
            if path:
                return _resolved(path, "system_stats")

    except Exception as e:
        logger.warning(f"Could not get ComfyUI system_stats from API: {e}")

    try:
        # Another approach: Check the extension settings
        r = http_session.get(f"{base_url}/extension_manager", timeout=5)

        if r.status_code == 200:
            reachable = True
            ext_data = r.json()
            logger.debug(f"ComfyUI extension_manager response: {ext_data}")
            # Some ComfyUI versions include paths in extension manager data
            if 'ComfyUI' in ext_data and 'path' in ext_data['ComfyUI']:
                comfy_path = ext_data['ComfyUI']['path']
                return _resolved(os.path.join(comfy_path, "output"), "extension manager")

    except Exception as e:
        logger.warning(f"Could not get ComfyUI extension manager info: {e}")

    # Fallback: well-known ComfyUI install locations — only meaningful for a
    # server on this machine
    if _is_local_host(base_url):
        possible_paths = [
            "C:/ComfyUI/output",  # Common Windows install
            "D:/ComfyUI/output",  # Alternative Windows drive
            "C:/ComfyUI_Portable/ComfyUI/output",  # Portable install
            "D:/ComfyUI_Portable/ComfyUI/output",  # Portable install, D: drive
            os.path.expanduser("~/ComfyUI/output"),  # User home
            "/ComfyUI/output",  # Linux/Mac common location
            "ComfyUI/output",  # Relative path (ComfyUI in project folder)
        ]

        for path in possible_paths:
            if os.path.exists(path):
                return _resolved(path, "known location")

    # Last resort: the default relative path. A server that answered but told
    # us nothing about its paths (remote instance, custom build) keeps this
    # answer and its outputs travel over HTTP; an unreachable one is retried.
    if reachable:
        _output_dir_cache[key] = "ComfyUI/output"
        logger.warning(f"ComfyUI server '{server.name}' does not expose its output directory — "
                       f"its outputs will be downloaded over HTTP (set its Output Directory to avoid this)")
    else:
        logger.error(f"Could not detect the output directory of ComfyUI server '{server.name}' ({base_url})!")
        logger.error(f"   Using default relative path: ComfyUI/output")
        logger.error(f"   If ComfyUI is installed elsewhere, set its Output Directory on the Configuration page")
    return "ComfyUI/output"


def get_comfyui_input_directory(server: ComfyUIServer = None):
    """
    Get the local path of a server's input directory (the current server
    unless one is passed).

    An explicitly configured directory wins; otherwise it is detected from the
    server's API or well-known install locations, and the result is cached per
    server. When the path is not reachable from this machine (remote server, or
    nothing detected), inputs are uploaded over HTTP instead.

    Returns:
        str: Path to the server's input directory
    """
    server = server or current_server()
    key = _cache_key(server)
    cached = _input_dir_cache.get(key)
    if cached:
        return cached

    def _resolved(path, source):
        _input_dir_cache[key] = path
        logger.info(f"ComfyUI input directory ({server.name}, {source}): {path}")
        return path

    # First, check if it's manually set for this server
    if server.input_dir:
        return _resolved(os.path.normpath(server.input_dir), "config")

    # 1. From the API: a "--input-directory" launch argument in system_stats
    #    argv, or (custom builds) a paths block. The path is on the server's
    #    own machine — usable here only when it exists on this machine too
    #    (e.g. a shared drive); otherwise inputs are uploaded over HTTP
    #    (prepare_comfyui_input_image).
    try:
        r = http_session.get(f"{server.url}/system_stats", timeout=5)
        if r.status_code == 200:
            stats = r.json()
            path = _dir_from_argv(_stats_argv(stats), '--input-directory') \
                or (stats.get('paths') or {}).get('input')
            if path:
                return _resolved(os.path.normpath(path), "system_stats")

    except Exception as e:
        logger.warning(f"Could not get ComfyUI settings or paths from API: {e}")

    # 2. Searching this machine for an install only makes sense for a server
    #    running on it: a folder that exists here says nothing about a remote one
    if _is_local_host(server.url):
        for path in ("C:/ComfyUI_Portable/ComfyUI/input", "C:/ComfyUI/input", "D:/ComfyUI/input",
                     "D:/ComfyUI_Portable/ComfyUI/input",
                     os.path.expanduser("~/ComfyUI/input")):
            if os.path.exists(path):
                return _resolved(os.path.normpath(path), "known location")

        # 3. Guess next to the output directory as a last resort
        output_dir = get_comfyui_output_directory(server)
        if output_dir:
            guess_input_dir = os.path.join(os.path.dirname(output_dir), "input")
            if os.path.exists(guess_input_dir):
                return _resolved(os.path.normpath(guess_input_dir), "output dir parent")

        # Not cached, so detection is retried once the server is reachable
        logger.error(f"Could not detect the input directory of ComfyUI server '{server.name}' ({server.url})!")
        logger.error("   Inputs will be uploaded over the API — set its Input Directory to use file copies")
    else:
        _input_dir_cache[key] = "ComfyUI/input"
        logger.info(f"ComfyUI server '{server.name}' is not on this machine — its inputs will be uploaded over HTTP")
    return "ComfyUI/input"


def _upload_input_image(server: ComfyUIServer, abs_image_path: str, relative_target: str, mime_hint: str = "image/png") -> str:
    """
    Upload a file into a server's input folder over HTTP — for servers whose
    input directory is not reachable from this machine (remote instance, or an
    undetected directory).

    Returns:
        str: Relative path for the LoadImage node (the untouched absolute path
        if the upload failed)
    """
    filename = os.path.basename(abs_image_path)
    # determine subfolder relative to input directory
    subfolder_target = os.path.dirname(relative_target).replace('\\', '/')

    upload_url = f"{server.url}/upload/image"
    logger.info(f"Uploading input to '{server.name}' at {upload_url} (subfolder: {subfolder_target})...")
    try:
        with open(abs_image_path, 'rb') as f:
            r = http_session.post(
                upload_url,
                files={"image": (filename, f, mime_hint)},
                data={"subfolder": subfolder_target, "type": "input"},
                timeout=15
            )
        if r.status_code == 200:
            resp = r.json()
            uploaded_name = resp.get('name', filename)
            uploaded_subfolder = resp.get('subfolder', subfolder_target)
            if uploaded_subfolder:
                return f"{uploaded_subfolder}/{uploaded_name}".replace('\\', '/')
            return uploaded_name
        logger.error(f"ComfyUI upload failed with status {r.status_code}: {r.text[:200]}")
    except Exception as upload_err:
        logger.error(f"Failed to upload image via ComfyUI API: {upload_err}")

    return abs_image_path.replace('\\', '/')


def prepare_comfyui_input_image(image_path):
    """
    Prepare an image path for the server's LoadImage node.

    If the image is outside the server's input directory, copies it there under
    a subfolder matching the project structure and returns the relative path.
    When that directory is not reachable from this machine (remote server, or
    nothing detected) the file is uploaded over HTTP instead.

    Args:
        image_path (str): Absolute or relative path to the image

    Returns:
        str: Relative path formatted for ComfyUI
    """
    return _prepare_comfyui_input(image_path, "image/png")


def prepare_comfyui_input_file(file_path, mime_hint="audio/mpeg"):
    """
    Prepare an arbitrary file (e.g. a voice reference audio clip for a
    Drama3LoadReferenceAudio node) for a server input node — same mechanics as
    prepare_comfyui_input_image, with a configurable upload mime hint.

    Args:
        file_path (str): Absolute or relative path to the file
        mime_hint (str): Mime type used when uploading over HTTP

    Returns:
        str: Relative path formatted for ComfyUI
    """
    return _prepare_comfyui_input(file_path, mime_hint)


def _prepare_comfyui_input(file_path, mime_hint):
    """Shared body of prepare_comfyui_input_image / prepare_comfyui_input_file."""
    if not file_path:
        return file_path

    # Resolve to absolute path
    abs_image_path = config.resolve_path(file_path)
    if not os.path.exists(abs_image_path):
        logger.warning(f"Input file path does not exist: {abs_image_path}")
        return file_path

    comfy_input_dir = get_comfyui_input_directory()
    if not comfy_input_dir:
        return abs_image_path.replace('\\', '/')

    norm_abs_image_path = abs_image_path.replace('\\', '/')
    if os.path.isdir(comfy_input_dir):
        norm_comfy_input_dir = comfy_input_dir.replace('\\', '/').rstrip('/')

        # If the file is already inside the ComfyUI input directory, return relative path
        if norm_abs_image_path.startswith(norm_comfy_input_dir + '/'):
            return norm_abs_image_path[len(norm_comfy_input_dir) + 1:]

    # Determine target relative path based on project folder structure
    if '/projects/' in norm_abs_image_path:
        relative_target = norm_abs_image_path.split('/projects/', 1)[1]
        relative_target = f"projects/{relative_target}"
    elif '/generated_images/' in norm_abs_image_path:
        relative_target = norm_abs_image_path.split('/generated_images/', 1)[1]
        relative_target = f"generated_images/{relative_target}"
    else:
        relative_target = os.path.basename(norm_abs_image_path)

    # A directory this machine can write to gets the file copied in (one that
    # was configured explicitly for a local server is created on demand);
    # anything else (remote server / undetected directory) gets it through the API
    server = comfyui_servers.current_server()
    configured_local_dir = bool(server.input_dir) and _is_local_host(server.url)
    if not os.path.isdir(comfy_input_dir) and not configured_local_dir:
        return _upload_input_image(server, abs_image_path, relative_target, mime_hint=mime_hint)

    # Destination inside ComfyUI input folder
    dest_path = os.path.normpath(os.path.join(comfy_input_dir, relative_target))

    # Copy the file to ComfyUI's input directory
    try:
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        shutil.copy2(abs_image_path, dest_path)
        logger.info(f"Copied input file to ComfyUI input directory: {dest_path}")
        return relative_target.replace('\\', '/')
    except Exception as e:
        logger.error(f"Failed to copy file to ComfyUI input directory: {e}")

        # As fallback, try uploading via HTTP
        return _upload_input_image(server, abs_image_path, relative_target, mime_hint=mime_hint)


def submit(workflow, server: ComfyUIServer = None):
    """
    Submit a workflow to a ComfyUI server (the current one unless one is
    passed) and return the response.

    Returns:
        dict with 'prompt_id' and 'number' of the prompt in queue
    """
    server = server or current_server()
    payload = {
        "prompt": workflow,
        "client_id": CLIENT_ID
    }

    try:
        r = http_session.post(
            f"{server.url}/prompt",
            json=payload,
            timeout=10
        )
    except requests.exceptions.RequestException as e:
        _note_connection_failure(server, e)
        raise

    if r.status_code != 200:
        logger.error(f"ComfyUI returned status {r.status_code}: {r.text}")
        raise Exception(f"ComfyUI returned status {r.status_code}: {r.text}")

    result = r.json()
    prompt_id = result.get('prompt_id')
    logger.info(f"Workflow submitted to '{server.name}': prompt_id={prompt_id}")
    # Let the item being processed learn its prompt (deep resume / cancel)
    comfyui_servers.report_prompt(prompt_id)
    return result


def _queue_ids(server: ComfyUIServer):
    """(running, pending) prompt ids on a server's queue — both empty when the
    queue cannot be read."""
    try:
        response = http_session.get(f"{server.url}/queue", timeout=5)
        if response.status_code == 200:
            data = response.json()
            running = {item[1] for item in data.get("queue_running") or [] if len(item) > 1}
            pending = {item[1] for item in data.get("queue_pending") or [] if len(item) > 1}
            return running, pending
    except Exception as e:
        logger.warning(f"Could not read the queue of ComfyUI server '{server.name}': {e}")
    return set(), set()


def is_prompt_reattachable(prompt_id: str, server: ComfyUIServer = None) -> bool:
    """
    True if it is safe to re-attach and wait on this prompt:
    - still running or pending in the ComfyUI queue, OR
    - finished successfully in history (with outputs).

    Cancelled/failed prompts remain in history with an error status —
    re-attaching to those would instantly fail the caller, so they are
    treated as NOT reattachable and the caller should submit fresh.
    """
    server = server or current_server()
    try:
        h_resp = http_session.get(f"{server.url}/history/{prompt_id}", timeout=5)
        if h_resp.status_code == 200:
            history = h_resp.json()
            if prompt_id in history:
                entry = history.get(prompt_id) or {}
                status = entry.get('status') or {}
                outputs = entry.get('outputs') or {}
                return status.get('status_str') == 'success' and bool(outputs)

        running, pending = _queue_ids(server)
        return prompt_id in running or prompt_id in pending
    except Exception as e:
        logger.warning(f"is_prompt_reattachable({prompt_id}) check failed: {e}")
        return False


def interrupt_generation(server: ComfyUIServer = None):
    """Interrupt the currently running generation on a ComfyUI server (the
    current one unless one is passed). Server-wide: every other prompt waiting
    on that server sees its render fail — cancel_prompt() targets one prompt."""
    server = server or current_server()
    try:
        r = http_session.post(f"{server.url}/interrupt", timeout=5)
        logger.info(f"ComfyUI interrupt sent to '{server.name}', status: {r.status_code}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"Failed to interrupt ComfyUI server '{server.name}': {e}")
        return False


def clear_queue(server: ComfyUIServer = None):
    """Clear all pending items from a ComfyUI server's queue."""
    server = server or current_server()
    try:
        r = http_session.post(
            f"{server.url}/queue",
            json={"clear": True},
            timeout=5
        )
        logger.info(f"ComfyUI queue clear sent to '{server.name}', status: {r.status_code}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"Failed to clear the queue of ComfyUI server '{server.name}': {e}")
        return False


def cancel_all(server: ComfyUIServer = None):
    """Interrupt current generation and clear the queue of one server."""
    interrupted = interrupt_generation(server)
    cleared = clear_queue(server)
    return interrupted or cleared


def cancel_prompt(prompt_id: str, server: ComfyUIServer = None) -> bool:
    """
    Stop one prompt on its server and leave every other prompt alone: the
    prompt is interrupted while it is executing, and removed from the pending
    queue otherwise. Returns False when the server no longer knows the prompt
    (already finished or cancelled).
    """
    server = server or current_server()
    running, pending = _queue_ids(server)
    try:
        if prompt_id in running:
            return interrupt_generation(server)
        if prompt_id in pending:
            r = http_session.post(f"{server.url}/queue", json={"delete": [prompt_id]}, timeout=5)
            logger.info(f"Removed pending prompt {prompt_id} from '{server.name}' (status {r.status_code})")
            return r.status_code == 200
    except Exception as e:
        logger.warning(f"Could not cancel prompt {prompt_id} on '{server.name}': {e}")
    logger.info(f"Prompt {prompt_id} is no longer queued on '{server.name}'")
    return False


async def async_wait_for_prompt_completion_with_progress(prompt_id, progress_callback=None, timeout=1800):
    """
    Wait for a specific prompt to complete using WebSockets to get real-time progress.
    Async version.
    """
    import asyncio
    import json
    import websockets
    from urllib.parse import urlparse
    import uuid
    import time
    from core.comfy_client import wait_for_prompt_completion, http_session

    # Every request in this wait goes to the server the prompt was submitted to
    base_url = current_server().url

    # Convert http(s)://... to ws(s)://... — must present the SAME client id the
    # prompt was submitted with, or ComfyUI won't route progress to us
    parsed_url = urlparse(base_url)
    ws_url = f"{'wss' if parsed_url.scheme == 'https' else 'ws'}://{parsed_url.netloc}/ws?clientId={CLIENT_ID}"

    # First, check if it's already in history (fast execution)
    for attempt in range(2): # Try twice with a tiny delay
        try:
            check_response = await asyncio.to_thread(http_session.get, f"{base_url}/history/{prompt_id}", timeout=2)
            if check_response.status_code == 200:
                history = check_response.json()
                if prompt_id in history:
                    logger.debug(f"Prompt {prompt_id} already in history, skipping WS progress.")
                    if progress_callback:
                        progress_callback(100, 100)
                    return wait_for_prompt_completion(prompt_id, timeout=10)
        except Exception as e:
            logger.debug(f"Initial history check attempt {attempt+1} failed: {e}")
        
        if attempt == 0:
            await asyncio.sleep(0.1) # Tiny sleep before second attempt

    async def _listen():
        logger.info(f"Connecting to ComfyUI WebSocket: {ws_url}")
        try:
            async with websockets.connect(ws_url) as websocket:
                start_time = time.time()
                last_history_check = 0 # Force immediate first check
                our_prompt_is_executing = False  # Only true when OUR prompt is actively running
                another_prompt_is_executing = False  # True when we've confirmed another prompt is running
                execution_start_time = None  # Track when our prompt actually starts
                currently_executing_prompt_id = None  # Track what prompt is executing right now
                
                while True:
                    current_time = time.time()
                    
                    # Use execution_start_time for timeout if our prompt has started,
                    # otherwise use a generous queue timeout
                    if our_prompt_is_executing and execution_start_time:
                        if current_time - execution_start_time > timeout:
                            return {'success': False, 'error': f'Timeout after {timeout}s of execution', 'outputs': []}
                    else:
                        # While queued, use a very generous timeout (e.g., 1 hour)
                        queue_timeout = max(timeout, 3600)
                        if current_time - start_time > queue_timeout:
                            return {'success': False, 'error': f'Queue timeout after {int(current_time - start_time)}s', 'outputs': []}

                    # Occasionally check history and queue manually as fallback
                    if current_time - last_history_check > 3.0:
                        last_history_check = current_time
                        try:
                            # 1. Check history
                            hist_result = await asyncio.to_thread(http_session.get, f"{base_url}/history/{prompt_id}", timeout=2)
                            if hist_result.status_code == 200:
                                history = hist_result.json()
                                if prompt_id in history:
                                    logger.info(f"Prompt {prompt_id} completed (found via history poll)")
                                    if progress_callback:
                                        progress_callback(100, 100)
                                    return wait_for_prompt_completion(prompt_id, timeout=5)

                            # 2. Not in history, check queue
                            queue_result = await asyncio.to_thread(http_session.get, f"{base_url}/queue", timeout=2)
                            if queue_result.status_code == 200:
                                queue_data = queue_result.json()
                                queue_running = queue_data.get("queue_running", [])
                                queue_pending = queue_data.get("queue_pending", [])
                                
                                is_in_queue = False
                                for item in queue_running + queue_pending:
                                    if len(item) > 1 and item[1] == prompt_id:
                                        is_in_queue = True
                                        break
                                        
                                if not is_in_queue:
                                    logger.info(f"Prompt {prompt_id} not in history or queue. Assuming canceled.")
                                    return {'success': False, 'error': f'Prompt {prompt_id} was canceled or removed from queue.', 'outputs': []}
                        except Exception as poll_err:
                            if isinstance(poll_err, InterruptedError) or "cannot schedule new futures after shutdown" in str(poll_err):
                                raise poll_err
                            logger.debug(f"Fallback poll failed: {poll_err}")

                    try:
                        message_raw = await asyncio.wait_for(websocket.recv(), timeout=2.0)

                        # ComfyUI broadcasts binary frames alongside JSON (latent
                        # previews, 0x01-prefixed). Decoding them as JSON used to
                        # raise and kill this whole listener, silently degrading
                        # every generation to no-progress polling — skip them.
                        if isinstance(message_raw, (bytes, bytearray)):
                            continue
                        try:
                            message = json.loads(message_raw)
                        except (ValueError, TypeError):
                            logger.debug(f"Skipping non-JSON WS frame: {str(message_raw)[:80]}")
                            continue

                        msg_type = message.get("type")
                        data = message.get("data", {})


                        if msg_type == "executing":
                            msg_prompt_id = data.get("prompt_id")
                            node = data.get("node")
                            
                            # Update global tracker for what's currently running
                            if msg_prompt_id:
                                currently_executing_prompt_id = msg_prompt_id
                                
                            if msg_prompt_id == prompt_id:
                                if node is None:
                                    # Our prompt finished execution
                                    logger.info(f"Prompt {prompt_id} execution finished (via WS)")
                                    if progress_callback:
                                        progress_callback(100, 100)
                                    return wait_for_prompt_completion(prompt_id, timeout=10)
                                else:
                                    # Our prompt started or is executing a node
                                    if not our_prompt_is_executing:
                                        logger.info(f"Prompt {prompt_id} started executing")
                                        our_prompt_is_executing = True
                                        execution_start_time = time.time()
                            # Other prompts' executing events (we share one client
                            # id across concurrent submissions) must not reset
                            # our own execution tracking

                        elif msg_type == "progress":
                            # Progress messages in newer ComfyUI versions include prompt_id
                            prog_prompt_id = data.get("prompt_id")
                            
                            is_our_progress = False
                            # 1. Direct match (best)
                            if prog_prompt_id == prompt_id:
                                is_our_progress = True
                            # 2. Fallback to global execution state tracker
                            elif prog_prompt_id is None:
                                if currently_executing_prompt_id == prompt_id:
                                    is_our_progress = True

                            if is_our_progress and progress_callback:
                                value = data.get("value", 0)
                                max_val = data.get("max", 0)
                                progress_callback(value, max_val)


                    except asyncio.TimeoutError:
                        continue
        except Exception as e:
            if isinstance(e, InterruptedError):
                raise e
            # A refused/dropped socket means the server is gone: take it out of
            # rotation so remaining items are routed to the other servers
            if isinstance(e, OSError) or "ConnectionError" in type(e).__name__:
                comfyui_servers.mark_offline(comfyui_servers.current_server().id)
            logger.error(f"WebSocket error in comfy_client: {e}")
            # Fallback to polling if WebSocket fails
            return wait_for_prompt_completion(prompt_id, timeout=timeout)

    # Run the async listener
    try:
        return await _listen()
    except Exception as e:
        logger.error(f"Error in async wait: {e}")
        # Always fallback to standard polling
        return wait_for_prompt_completion(prompt_id, timeout=timeout)

def wait_for_prompt_completion_with_progress(prompt_id, progress_callback=None, timeout=1800):
    """
    Wait for a specific prompt to complete using WebSockets to get real-time progress.
    Synchronous wrapper for async_wait_for_prompt_completion_with_progress.
    """
    import asyncio
    
    try:
        # Check if we are already in an event loop
        try:
            loop = asyncio.get_running_loop()
            if loop.is_running():
                # Cannot use asyncio.run() inside a running loop.
                # Fallback to synchronous polling for safety in this edge case.
                logger.warning(f"wait_for_prompt_completion_with_progress called from running loop. Falling back to polling.")
                return wait_for_prompt_completion(prompt_id, timeout=timeout)
        except RuntimeError:
            pass

        return asyncio.run(async_wait_for_prompt_completion_with_progress(prompt_id, progress_callback, timeout))
    except Exception as e:
        logger.error(f"Error running asyncio loop in comfy_client: {e}")
        # Always fallback to standard polling
        return wait_for_prompt_completion(prompt_id, timeout=timeout)



def wait_for_prompt_completion(prompt_id, timeout=1800):
    """
    Wait for a specific prompt to complete and check for errors.

    Args:
        prompt_id: The prompt ID to wait for
        timeout: Maximum time to wait in seconds (default: 30 minutes)

    Returns:
        dict with 'success' (bool), 'outputs' (list of output files), 'error' (str if failed)
    """
    base_url = current_server().url
    logger.info(f"Waiting for prompt {prompt_id} completion (timeout: {timeout}s)")
    start_time = time.time()
    last_status_check = 0

    while True:
        elapsed = time.time() - start_time

        if elapsed > timeout:
            # Check queue status before giving up
            try:
                queue_response = http_session.get(f"{base_url}/queue", timeout=5)
                if queue_response.status_code == 200:
                    queue_data = queue_response.json()
                    queue_running = queue_data.get("queue_running", [])
                    queue_pending = queue_data.get("queue_pending", [])
                    return {
                        'success': False,
                        'error': f'Timeout after {int(elapsed)}s. Queue running: {len(queue_running)}, pending: {len(queue_pending)}',
                        'outputs': []
                    }
            except:
                pass

            return {
                'success': False,
                'error': f'Timeout waiting for prompt {prompt_id} after {int(elapsed)}s',
                'outputs': []
            }

        try:
            # Check prompt status
            response = http_session.get(f"{base_url}/history/{prompt_id}", timeout=10)

            if response.status_code != 200:
                time.sleep(2)
                continue

            history = response.json()

            if prompt_id not in history:
                # If it's not in history, check if it's still in the queue.
                # If it's in neither, it was likely canceled/interrupted.
                try:
                    queue_resp = http_session.get(f"{base_url}/queue", timeout=5)
                    if queue_resp.status_code == 200:
                        queue_data = queue_resp.json()
                        queue_running = queue_data.get("queue_running", [])
                        queue_pending = queue_data.get("queue_pending", [])
                        
                        is_in_queue = False
                        for item in queue_running + queue_pending:
                            if len(item) > 1 and item[1] == prompt_id:
                                is_in_queue = True
                                break
                                
                        if not is_in_queue:
                            logger.info(f"Prompt {prompt_id} not found in history or queue. Assuming canceled.")
                            return {
                                'success': False,
                                'error': f'Prompt {prompt_id} was canceled or removed from queue.',
                                'outputs': []
                            }
                except Exception as e:
                    logger.debug(f"Failed to check queue status: {e}")

                time.sleep(2)
                continue

            prompt_data = history[prompt_id]
            status = prompt_data.get("status", {})

            # Print status every 30 seconds
            if elapsed - last_status_check > 30:
                last_status_check = elapsed
                status_str = status.get("status", "unknown")
                logger.debug(f"Prompt {prompt_id[:8]}... status: {status_str} ({int(elapsed)}s elapsed)")
                print(f"       [STATUS] {status_str} ({int(elapsed)}s elapsed)")

            # Check if completed
            if status.get("completed", False):
                # Get outputs
                outputs = prompt_data.get("outputs", {})
                output_files = []

                # Extract output files from all nodes
                for node_id, node_output in outputs.items():
                    # Check for video outputs
                    if "video" in node_output and len(node_output["video"]) > 0:
                        for video_info in node_output["video"]:
                            filename = video_info.get("filename", "")
                            subfolder = video_info.get("subfolder", "")
                            output_files.append({
                                'type': 'video',
                                'filename': filename,
                                'subfolder': subfolder
                            })

                    # Check for gifs outputs (often used by VHS_VideoCombine)
                    if "gifs" in node_output and len(node_output["gifs"]) > 0:
                        for gif_info in node_output["gifs"]:
                            filename = gif_info.get("filename", "")
                            subfolder = gif_info.get("subfolder", "")
                            output_files.append({
                                'type': 'video',
                                'filename': filename,
                                'subfolder': subfolder
                            })

                    # Check for audio outputs (SaveAudio / PreviewAudio / ACE-Step
                    # music workflows emit their files under the "audio" key)
                    if "audio" in node_output and len(node_output["audio"]) > 0:
                        for audio_info in node_output["audio"]:
                            filename = audio_info.get("filename", "")
                            subfolder = audio_info.get("subfolder", "")
                            output_files.append({
                                'type': 'audio',
                                'filename': filename,
                                'subfolder': subfolder
                            })

                    # Check for images - but filter for video files (.mp4, .webm, etc.)
                    # ComfyUI's SaveVideo node sometimes outputs to the "images" field
                    if "images" in node_output and len(node_output["images"]) > 0:
                        for img_info in node_output["images"]:
                            filename = img_info.get("filename", "")
                            subfolder = img_info.get("subfolder", "")

                            # Check if it's actually a video file
                            if any(filename.lower().endswith(ext) for ext in ['.mp4', '.webm', '.avi', '.mov', '.mkv']):
                                output_files.append({
                                    'type': 'video',
                                    'filename': filename,
                                    'subfolder': subfolder
                                })
                            elif any(filename.lower().endswith(ext) for ext in ['.mp3', '.wav', '.flac', '.ogg', '.m4a', '.aac']):
                                # Audio emitted through the images field (some
                                # audio node packs do this)
                                output_files.append({
                                    'type': 'audio',
                                    'filename': filename,
                                    'subfolder': subfolder
                                })
                            else:
                                # Regular image
                                output_files.append({
                                    'type': 'image',
                                    'filename': filename,
                                    'subfolder': subfolder
                                })

                logger.info(f"Prompt {prompt_id[:8]}... completed successfully with {len(output_files)} output(s)")

                # Log details of each output file for debugging
                for i, output in enumerate(output_files):
                    logger.debug(f"  Output {i+1}: type={output['type']}, filename={output['filename']}, subfolder='{output.get('subfolder', '')}'")
                    if output['type'] == 'video':
                        print(f"  [VIDEO] Found: {output['filename']} (subfolder: '{output.get('subfolder', '')}')")

                return {
                    'success': True,
                    'outputs': output_files,
                    'error': None
                }

            # Check for errors
            if status.get("status", "") == "error":
                error_details = status.get("message", "Unknown error")
                logger.error(f"Prompt {prompt_id[:8]}... failed: {error_details}")
                # Try to get more error details
                if "node_errors" in prompt_data:
                    node_errors = prompt_data["node_errors"]
                    error_details += f" | Nodes with errors: {list(node_errors.keys())}"
                return {
                    'success': False,
                    'error': f'ComfyUI error: {error_details}',
                    'outputs': []
                }

            # Still processing
            if status.get("status", "") in ["queued", "processing"]:
                time.sleep(2)
                continue

        except Exception as e:
            time.sleep(2)
            continue


def _download_cache_dir(server: ComfyUIServer, subfolder=None) -> str:
    """Folder a server's downloaded outputs are cached in (under the output dir)."""
    parts = [config.resolve_path(getattr(config, "ABS_OUTPUT_DIR", "output")), "comfyui_cache", server.id]
    if subfolder:
        # Subfolders come off the wire: keep them inside the cache
        safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", subfolder).strip("._")
        if safe:
            parts.append(safe)
    return os.path.join(*parts)


def _prune_download_cache(cache_root: str) -> None:
    """Drop cached downloads older than DOWNLOAD_CACHE_MAX_AGE."""
    cutoff = time.time() - DOWNLOAD_CACHE_MAX_AGE
    for root, _dirs, files in os.walk(cache_root):
        for name in files:
            path = os.path.join(root, name)
            try:
                if os.path.getmtime(path) < cutoff:
                    os.remove(path)
            except OSError:
                pass


def _download_output(server: ComfyUIServer, filename: str, subfolder=None):
    """
    Fetch a generated file from a server whose output directory is not on this
    machine (remote instance, or an undetected directory) through its /view
    endpoint into the local download cache.

    Returns:
        str: Local path of the downloaded file, or None when the server has none
    """
    query = f"filename={quote(filename)}&type=output"
    if subfolder:
        query += f"&subfolder={quote(subfolder)}"
    try:
        response = http_session.get(f"{server.url}/view?{query}", timeout=(10, 300), stream=True)
        if response.status_code != 200:
            logger.debug(f"'{server.name}' has no output '{filename}' (status {response.status_code})")
            return None
        cache_dir = _download_cache_dir(server, subfolder)
        os.makedirs(cache_dir, exist_ok=True)
        dest_path = os.path.join(cache_dir, os.path.basename(filename))
        with open(dest_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    f.write(chunk)
        _prune_download_cache(os.path.join(cache_dir, os.pardir))
        logger.info(f"Downloaded '{filename}' from '{server.name}': {dest_path}")
        return dest_path
    except Exception as e:
        logger.error(f"Failed to download '{filename}' from '{server.name}': {e}")
        return None


def get_output_file_path(filename, project_id=None, subfolder=None, file_type='video'):
    """
    Resolve the local absolute path for a file generated by ComfyUI.

    Serves the file straight off the server's output directory when that is on
    this machine; otherwise (remote server, or an undetected directory) the
    file is downloaded through the server's /view endpoint.

    Args:
        filename: The name of the file or a dictionary containing 'filename' and 'subfolder'
        project_id: Optional project ID to help resolve relative paths
        subfolder: Optional subfolder within ComfyUI output directory
        file_type: 'video', 'image', or 'temp'

    Returns:
        str: Absolute path to the file
    """
    # Handle dictionary input (common mistake in caller)
    if isinstance(filename, dict):
        logger.debug(f"get_output_file_path received a dict instead of string: {filename}")
        if not subfolder:
            subfolder = filename.get('subfolder')
        filename = filename.get('filename')

    # Guard against coroutines (root cause of 'stat: path should be string... not coroutine' error)
    if hasattr(filename, '__await__'):
        import traceback
        logger.error(f"CRITICAL BUG: get_output_file_path received a coroutine for filename!")
        logger.error(f"Coroutine: {filename}")
        logger.error(f"Traceback:\n{''.join(traceback.format_stack())}")
        raise TypeError(f"get_output_file_path: filename should be string, not coroutine: {filename}")

    if not filename:
        return ""

    logger.debug(f"Getting output file path: {filename} (subfolder: '{subfolder}', type: {file_type})")

    # Get ComfyUI's actual output directory
    comfy_output_dir = get_comfyui_output_directory()

    # List of paths to try, in order
    candidate_paths = []

    # ComfyUI default output directory
    if subfolder:
        candidate_paths.append(os.path.join(comfy_output_dir, subfolder, filename))
    else:
        candidate_paths.append(os.path.join(comfy_output_dir, filename))

    # For videos, try alternative paths
    if file_type == 'video':
        # ComfyUI saves videos in a 'video' subfolder
        candidate_paths.append(os.path.join(comfy_output_dir, "video", filename))

        # Try without the trailing underscore if filename ends with one
        if filename.endswith('_'):
            filename_without_underscore = filename[:-1]
            candidate_paths.append(os.path.join(comfy_output_dir, filename_without_underscore))
            candidate_paths.append(os.path.join(comfy_output_dir, "video", filename_without_underscore))
    elif file_type == 'audio':
        # SaveAudio / PreviewAudio write into an 'audio' subfolder unless a
        # prefix says otherwise
        if subfolder != "audio":
            candidate_paths.append(os.path.join(comfy_output_dir, "audio", filename))

    # Try each candidate path
    for path in candidate_paths:
        abs_path = config.resolve_path(path)
        if os.path.exists(abs_path):
            logger.debug(f"Output file found: {abs_path}")
            return abs_path

    # Not on this disk: remote server, or an undetected directory — pull it
    # through the server's /view endpoint instead
    downloaded = _download_output(comfyui_servers.current_server(), filename, subfolder)
    if downloaded:
        return downloaded

    # If none of the exact paths work, try searching for files with similar names
    if file_type == 'video':
        logger.warning(f"Video not found at expected paths, searching for similar files...")
        # Extract the base part of the filename (before the frame count)
        # Example: 1771452785243_86b45e92_shot_003_00001_.mp4 -> 1771452785243_86b45e92_shot_003
        import re
        base_match = re.match(r'^(.*_shot_\d+)_\d+_(\.)?mp4$', filename)
        if base_match:
            base_name = base_match.group(1)
            # Search for any files starting with this base name
            if os.path.exists(comfy_output_dir):
                for file in os.listdir(comfy_output_dir):
                    if file.startswith(base_name) and file.endswith('.mp4'):
                        found_path = os.path.join(comfy_output_dir, file)
                        logger.info(f"Found video with similar name: {found_path}")
                        return config.resolve_path(found_path)

    # Log the expected path even if not found
    logger.warning(f"Output file not found at any expected path")
    logger.warning(f"  ComfyUI output dir: {comfy_output_dir}")
    logger.warning(f"  Tried paths: {candidate_paths}")

    # Return the primary expected path (even though it doesn't exist)
    return os.path.abspath(candidate_paths[0])