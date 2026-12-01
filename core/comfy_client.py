import requests
import uuid
import time
import config
import os
from core.logger_config import get_logger

# Use a project to pool TCP connections and prevent socket exhaustion (WinError 10055)
http_session = requests.Session()

# One stable client id per process, shared by prompt submission AND the WS
# progress listener. Newer ComfyUI builds target executing/progress events to
# the socket of the client that submitted the prompt — a listener with a
# different random id never receives them, leaving every progress bar at 0%.
CLIENT_ID = str(uuid.uuid4())

# Get logger for ComfyUI API operations
logger = get_logger(__name__)

# Cache for ComfyUI output directory
_comfy_output_dir = None

# Cache for ComfyUI input directory
_comfy_input_dir = None



def is_comfyui_running():
    """Check if ComfyUI is currently running and accessible."""
    try:
        r = http_session.get(f"{config.COMFY_URL}/system_stats", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def get_comfyui_output_directory():
    """
    Get ComfyUI's actual output directory from the API.

    Returns:
        str: Path to ComfyUI's output directory
    """
    global _comfy_output_dir

    if _comfy_output_dir:
        return _comfy_output_dir

    # First, check if it's manually set in config
    if config.COMFY_OUTPUT_DIR:
        _comfy_output_dir = os.path.normpath(config.COMFY_OUTPUT_DIR)
        logger.info(f"ComfyUI output directory from config: {_comfy_output_dir}")
        return _comfy_output_dir

    logger.info("Attempting to detect ComfyUI output directory from API...")

    try:
        # Try to get ComfyUI settings - this includes path information
        r = http_session.get(f"{config.COMFY_URL}/settings", timeout=5)

        if r.status_code == 200:
            settings = r.json()
            logger.debug(f"ComfyUI settings response keys: {list(settings.keys())}")

            # Log the entire settings for debugging (be careful not to log sensitive data)
            logger.debug(f"ComfyUI settings: {settings}")

            # Check for ComfyUI's paths in settings
            # The key might vary depending on ComfyUI version
            possible_keys = ['output_directory', 'outputDir', 'output_dir', 'path_output']

            for key in possible_keys:
                if key in settings:
                    _comfy_output_dir = settings[key]
                    logger.info(f"ComfyUI output directory from API ({key}): {_comfy_output_dir}")
                    return _comfy_output_dir

    except Exception as e:
        logger.warning(f"Could not get ComfyUI settings from API: {e}")

    try:
        # Alternative: Try the system_stats endpoint
        r = http_session.get(f"{config.COMFY_URL}/system_stats", timeout=5)

        if r.status_code == 200:
            stats = r.json()
            logger.debug(f"ComfyUI system_stats response: {stats}")

            # Look for path information in various possible fields
            if 'paths' in stats:
                paths = stats['paths']
                logger.debug(f"ComfyUI paths: {paths}")
                if 'output' in paths:
                    _comfy_output_dir = paths['output']
                    logger.info(f"ComfyUI output directory from system_stats: {_comfy_output_dir}")
                    return _comfy_output_dir

    except Exception as e:
        logger.warning(f"Could not get ComfyUI system_stats from API: {e}")

    try:
        # Another approach: Check the extension settings
        r = http_session.get(f"{config.COMFY_URL}/extension_manager", timeout=5)

        if r.status_code == 200:
            ext_data = r.json()
            logger.debug(f"ComfyUI extension_manager response: {ext_data}")
            # Some ComfyUI versions include paths in extension manager data
            if 'ComfyUI' in ext_data and 'path' in ext_data['ComfyUI']:
                comfy_path = ext_data['ComfyUI']['path']
                _comfy_output_dir = os.path.join(comfy_path, "output")
                logger.info(f"ComfyUI output directory from extension manager: {_comfy_output_dir}")
                return _comfy_output_dir

    except Exception as e:
        logger.warning(f"Could not get ComfyUI extension manager info: {e}")

    # Fallback: try to detect from COMFY_URL and known locations
    # If ComfyUI is at http://127.0.0.1:8188, it might be installed in various locations
    possible_paths = [
        "C:/ComfyUI/output",  # Common Windows install
        "D:/ComfyUI/output",  # Alternative Windows drive
        os.path.expanduser("~/ComfyUI/output"),  # User home
        "/ComfyUI/output",  # Linux/Mac common location
        "ComfyUI/output",  # Relative path (ComfyUI in project folder)
    ]

    for path in possible_paths:
        if os.path.exists(path):
            _comfy_output_dir = path
            logger.info(f"ComfyUI output directory detected by file existence: {_comfy_output_dir}")
            return _comfy_output_dir

    # Last resort: use the default relative path but warn about it
    _comfy_output_dir = "ComfyUI/output"
    logger.error(f"Could not detect ComfyUI output directory from API or file system!")
    logger.error(f"   Using default relative path: {_comfy_output_dir}")
    logger.error(f"   If ComfyUI is installed elsewhere, set COMFY_OUTPUT_DIR in config.py")
    return _comfy_output_dir


def get_comfyui_input_directory():
    """
    Get ComfyUI's actual input directory from the config or API.

    Returns:
        str: Path to ComfyUI's input directory
    """
    global _comfy_input_dir

    if _comfy_input_dir:
        return _comfy_input_dir

    # First, check if it's manually set in config
    if getattr(config, 'COMFY_INPUT_DIR', None):
        _comfy_input_dir = os.path.normpath(config.COMFY_INPUT_DIR)
        logger.info(f"ComfyUI input directory from config: {_comfy_input_dir}")
        return _comfy_input_dir

    logger.info("Attempting to detect ComfyUI input directory...")

    # 1. Try to detect from API system_stats argv
    try:
        r = http_session.get(f"{config.COMFY_URL}/system_stats", timeout=5)
        if r.status_code == 200:
            stats = r.json()
            system_info = stats.get('system', {})
            argv = system_info.get('argv', [])
            for i, arg in enumerate(argv):
                if arg == '--input-directory' and i + 1 < len(argv):
                    _comfy_input_dir = os.path.normpath(argv[i+1])
                    logger.info(f"ComfyUI input directory from API argv: {_comfy_input_dir}")
                    return _comfy_input_dir
            
            if 'paths' in stats and 'input' in stats['paths']:
                _comfy_input_dir = os.path.normpath(stats['paths']['input'])
                logger.info(f"ComfyUI input directory from system_stats API: {_comfy_input_dir}")
                return _comfy_input_dir
    except Exception as e:
        logger.warning(f"Could not get ComfyUI settings or paths from API: {e}")

    # 2. Check common standard locations first (since output directory can be redirected)
    possible_paths = [
        "C:/ComfyUI_Portable/ComfyUI/input",
        "C:/ComfyUI/input",
        "D:/ComfyUI/input",
        os.path.expanduser("~/ComfyUI/input"),
    ]

    for path in possible_paths:
        if os.path.exists(path):
            _comfy_input_dir = os.path.normpath(path)
            logger.info(f"ComfyUI input directory detected by file existence: {_comfy_input_dir}")
            return _comfy_input_dir

    # 3. Guess based on ComfyUI's output directory only as a last resort fallback
    output_dir = get_comfyui_output_directory()
    if output_dir:
        parent_dir = os.path.dirname(output_dir)
        guess_input_dir = os.path.join(parent_dir, "input")
        if os.path.exists(guess_input_dir):
            _comfy_input_dir = os.path.normpath(guess_input_dir)
            logger.info(f"Guessed ComfyUI input directory from output dir parent: {_comfy_input_dir}")
            return _comfy_input_dir

    # Last resort: use default relative path
    _comfy_input_dir = "ComfyUI/input"
    logger.error(f"Could not detect ComfyUI input directory! Using default: {_comfy_input_dir}")
    return _comfy_input_dir


def prepare_comfyui_input_image(image_path):
    """
    Prepare an image path for ComfyUI.
    If the image is outside ComfyUI's input directory, copies it to the
    ComfyUI input directory under a subfolder matching the project structure
    and returns the relative path for LoadImage node.

    Args:
        image_path (str): Absolute or relative path to the image

    Returns:
        str: Relative path formatted for ComfyUI
    """
    if not image_path:
        return image_path

    # Resolve to absolute path
    abs_image_path = config.resolve_path(image_path)
    if not os.path.exists(abs_image_path):
        logger.warning(f"Input image path does not exist: {abs_image_path}")
        return image_path

    # Detect input folder
    comfy_input_dir = get_comfyui_input_directory()
    if not comfy_input_dir:
        return abs_image_path.replace('\\', '/')

    # Normalize paths
    norm_abs_image_path = abs_image_path.replace('\\', '/')
    norm_comfy_input_dir = comfy_input_dir.replace('\\', '/').rstrip('/')

    # If the image is already inside the ComfyUI input directory, return relative path
    if norm_abs_image_path.startswith(norm_comfy_input_dir + '/'):
        relative_path = norm_abs_image_path[len(norm_comfy_input_dir) + 1:]
        return relative_path

    # Determine target relative path based on project folder structure
    if '/projects/' in norm_abs_image_path:
        relative_target = norm_abs_image_path.split('/projects/', 1)[1]
        relative_target = f"projects/{relative_target}"
    elif '/generated_images/' in norm_abs_image_path:
        relative_target = norm_abs_image_path.split('/generated_images/', 1)[1]
        relative_target = f"generated_images/{relative_target}"
    else:
        relative_target = os.path.basename(norm_abs_image_path)

    # Destination inside ComfyUI input folder
    dest_path = os.path.normpath(os.path.join(comfy_input_dir, relative_target))

    # Copy the file to ComfyUI's input directory
    try:
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)
        import shutil
        shutil.copy2(abs_image_path, dest_path)
        logger.info(f"Copied input image to ComfyUI input directory: {dest_path}")
        return relative_target.replace('\\', '/')
    except Exception as e:
        logger.error(f"Failed to copy image to ComfyUI input directory: {e}")
        
        # As fallback, try uploading via HTTP
        try:
            filename = os.path.basename(abs_image_path)
            # determine subfolder relative to input directory
            subfolder_target = os.path.dirname(relative_target).replace('\\', '/')
            
            upload_url = f"{config.COMFY_URL}/upload/image"
            logger.info(f"Attempting to upload file via API to {upload_url} (subfolder: {subfolder_target})...")
            with open(abs_image_path, 'rb') as f:
                r = http_session.post(
                    upload_url,
                    files={"image": (filename, f, "image/png")},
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
        except Exception as upload_err:
            logger.error(f"Failed to upload image via ComfyUI API fallback: {upload_err}")

        return abs_image_path.replace('\\', '/')


def submit(workflow):
    """
    Submit a workflow to ComfyUI and return the response.

    Returns:
        dict with 'prompt_id' and 'number' of the prompt in queue
    """
    payload = {
        "prompt": workflow,
        "client_id": CLIENT_ID
    }

    r = http_session.post(
        f"{config.COMFY_URL}/prompt",
        json=payload,
        timeout=10
    )

    if r.status_code != 200:
        logger.error(f"ComfyUI returned status {r.status_code}: {r.text}")
        raise Exception(f"ComfyUI returned status {r.status_code}: {r.text}")

    result = r.json()
    prompt_id = result.get('prompt_id')
    logger.info(f"Workflow submitted: prompt_id={prompt_id}")
    return result


def is_prompt_reattachable(prompt_id: str) -> bool:
    """
    True if it is safe to re-attach and wait on this prompt:
    - still running or pending in the ComfyUI queue, OR
    - finished successfully in history (with outputs).

    Cancelled/failed prompts remain in history with an error status —
    re-attaching to those would instantly fail the caller, so they are
    treated as NOT reattachable and the caller should submit fresh.
    """
    try:
        h_resp = http_session.get(f"{config.COMFY_URL}/history/{prompt_id}", timeout=5)
        if h_resp.status_code == 200:
            history = h_resp.json()
            if prompt_id in history:
                entry = history.get(prompt_id) or {}
                status = entry.get('status') or {}
                outputs = entry.get('outputs') or {}
                return status.get('status_str') == 'success' and bool(outputs)

        q_resp = http_session.get(f"{config.COMFY_URL}/queue", timeout=5)
        if q_resp.status_code == 200:
            q_data = q_resp.json()
            for q_item in q_data.get("queue_running", []) + q_data.get("queue_pending", []):
                if len(q_item) > 1 and q_item[1] == prompt_id:
                    return True
        return False
    except Exception as e:
        logger.warning(f"is_prompt_reattachable({prompt_id}) check failed: {e}")
        return False


def interrupt_generation():
    """Interrupt the currently running generation in ComfyUI."""
    try:
        r = http_session.post(f"{config.COMFY_URL}/interrupt", timeout=5)
        logger.info(f"ComfyUI interrupt sent, status: {r.status_code}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"Failed to interrupt ComfyUI: {e}")
        return False


def clear_queue():
    """Clear all pending items from the ComfyUI queue."""
    try:
        r = http_session.post(
            f"{config.COMFY_URL}/queue",
            json={"clear": True},
            timeout=5
        )
        logger.info(f"ComfyUI queue clear sent, status: {r.status_code}")
        return r.status_code == 200
    except Exception as e:
        logger.error(f"Failed to clear ComfyUI queue: {e}")
        return False


def cancel_all():
    """Interrupt current generation and clear the queue."""
    interrupted = interrupt_generation()
    cleared = clear_queue()
    return interrupted or cleared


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

    # Convert http://... to ws://... — must present the SAME client id the
    # prompt was submitted with, or ComfyUI won't route progress to us
    parsed_url = urlparse(config.COMFY_URL)
    ws_url = f"ws://{parsed_url.netloc}/ws?clientId={CLIENT_ID}"

    # First, check if it's already in history (fast execution)
    for attempt in range(2): # Try twice with a tiny delay
        try:
            check_response = await asyncio.to_thread(http_session.get, f"{config.COMFY_URL}/history/{prompt_id}", timeout=2)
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
                            hist_result = await asyncio.to_thread(http_session.get, f"{config.COMFY_URL}/history/{prompt_id}", timeout=2)
                            if hist_result.status_code == 200:
                                history = hist_result.json()
                                if prompt_id in history:
                                    logger.info(f"Prompt {prompt_id} completed (found via history poll)")
                                    if progress_callback:
                                        progress_callback(100, 100)
                                    return wait_for_prompt_completion(prompt_id, timeout=5)

                            # 2. Not in history, check queue
                            queue_result = await asyncio.to_thread(http_session.get, f"{config.COMFY_URL}/queue", timeout=2)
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
    logger.info(f"Waiting for prompt {prompt_id} completion (timeout: {timeout}s)")
    start_time = time.time()
    last_status_check = 0

    while True:
        elapsed = time.time() - start_time

        if elapsed > timeout:
            # Check queue status before giving up
            try:
                queue_response = http_session.get(f"{config.COMFY_URL}/queue", timeout=5)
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
            response = http_session.get(f"{config.COMFY_URL}/history/{prompt_id}", timeout=10)

            if response.status_code != 200:
                time.sleep(2)
                continue

            history = response.json()

            if prompt_id not in history:
                # If it's not in history, check if it's still in the queue.
                # If it's in neither, it was likely canceled/interrupted.
                try:
                    queue_resp = http_session.get(f"{config.COMFY_URL}/queue", timeout=5)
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


def get_output_file_path(filename, project_id=None, subfolder=None, file_type='video'):
    """
    Resolve the local absolute path for a file generated by ComfyUI.
    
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

    # Try each candidate path
    for path in candidate_paths:
        abs_path = config.resolve_path(path)
        if os.path.exists(abs_path):
            logger.debug(f"Output file found: {abs_path}")
            return abs_path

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