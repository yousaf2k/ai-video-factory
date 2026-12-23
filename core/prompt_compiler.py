import json
import copy
import os
import logging
import config

# Set up logging
logger = logging.getLogger(__name__)

def load_workflow(path, video_length_seconds=None, aspect_ratio=None, draft_low_res_video=False, workflow_config=None, resolution=None):
    """Load workflow and optionally set video length and dimensions"""
    if not os.path.isabs(path):
        # Resolve relative to the project root (one level up from core/)
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        path = os.path.join(base_dir, path)

    with open(path,"r",encoding="utf-8") as f:
        workflow = json.load(f)

    # Get dimensions from config (use video dimensions for video workflow)
    if aspect_ratio is None:
        aspect_ratio = config.VIDEO_ASPECT_RATIO

    # MiniMax H3 workflows (detected via filename marker) use a fixed
    # megapixel-based resolution table (all outputs multiples of 32) instead
    # of the standard resolution calculation
    workflow_filename = os.path.basename(path).lower()
    minimax_h3_marker = getattr(config, 'MINIMAX_H3_WORKFLOW_MARKER', 'minimax_h3')
    is_minimax_h3 = minimax_h3_marker in workflow_filename

    if is_minimax_h3:
        from core.config_utils import calculate_minimax_h3_dimensions
        width, height = calculate_minimax_h3_dimensions(
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            draft_low_res_video=draft_low_res_video
        )
        logger.info(f"[RESOLUTION] MiniMax H3 workflow detected: using {width}x{height} (multiple of 32)")
    else:
        width, height = config.calculate_video_dimensions(aspect_ratio=aspect_ratio, draft_low_res_video=draft_low_res_video, resolution=resolution)

    # Get workflow settings for node IDs
    if not workflow_config:
        work_name = getattr(config, 'VIDEO_WORKFLOW', 'default')
        workflow_config = getattr(config, 'VIDEO_WORKFLOWS', {}).get(work_name, None)

    wan_video_node_id = None
    if workflow_config:
        wan_video_node_id = workflow_config.get('wan_video_node_id')

    # Check if workflow is in UI format (has "nodes" array) or API format (node IDs as keys)
    if "nodes" in workflow:
        # Build a link lookup table: link_id -> [source_node_id, source_slot]
        link_lookup = {}
        if "links" in workflow:
            for link in workflow["links"]:
                # Link format: [link_id, source_node_id, source_slot, target_node_id, target_slot, type]
                if len(link) >= 3:
                    link_lookup[str(link[0])] = [str(link[1]), link[2]]

        # Convert from UI format to API format for ComfyUI
        api_format = {}
        for node in workflow["nodes"]:
            node_id = str(node["id"])
            node_data = {
                "class_type": node.get("type", ""),
                "inputs": {}
            }

            # Add inputs from the node's input connections
            if "inputs" in node:
                for input_def in node["inputs"]:
                    input_name = input_def["name"]
                    # If there's a link, it's a connection between nodes
                    if "link" in input_def and input_def["link"] is not None:
                        # Convert link ID to [source_node_id, source_slot]
                        link_id = str(input_def["link"])
                        if link_id in link_lookup:
                            node_data["inputs"][input_name] = link_lookup[link_id]
                        else:
                            # Fallback
                            node_data["inputs"][input_name] = [str(input_def["link"])]
                    # Otherwise it might be a widget value
                    elif "widget" in input_def:
                        # Will be processed in widgets_values section below
                        pass

            # Add widgets_values as inputs (for non-connected inputs)
            if "widgets_values" in node:
                widgets = node["widgets_values"]
                node_type = node.get("type", "")

                # Specialized handling for each node type based on their input structure
                # For LoadImage, widgets_values contains [filename, subtype]
                if node_type == "LoadImage" and len(widgets) >= 1:
                    node_data["inputs"]["image"] = widgets[0]
                # For CLIPTextEncode, widgets_values contains the text
                elif node_type == "CLIPTextEncode" and len(widgets) >= 1:
                    node_data["inputs"]["text"] = widgets[0]
                # For SaveVideo, widgets_values contains [fps, codec, format, filename_prefix, save_output]
                elif node_type == "SaveVideo" and len(widgets) >= 4:
                    node_data["inputs"]["fps"] = widgets[0]
                    node_data["inputs"]["codec"] = widgets[1]
                    node_data["inputs"]["format"] = widgets[2]
                    node_data["inputs"]["filename_prefix"] = widgets[3]
                    if len(widgets) >= 5:
                        node_data["inputs"]["save_output"] = widgets[4]
                # For WanImageToVideo or WanFirstLastFrameToVideo, widgets_values contains [width, height, frames, batch_size]
                elif node_type in ["WanImageToVideo", "WanFirstLastFrameToVideo", "WanVideoTextToVideo", "WanVideoFirstLastFrameToVideo", "WanVideoSampler", "WanSampler", "WanVideoGenerator"] and len(widgets) >= 4:
                    # Use config dimensions instead of hardcoded values
                    node_data["inputs"]["width"] = width
                    node_data["inputs"]["height"] = height
                    node_data["inputs"]["batch_size"] = widgets[3]
                    frames = widgets[2]
                    # Set video length if specified
                    if video_length_seconds and node_id == wan_video_node_id:
                        frames = int(video_length_seconds * config.VIDEO_FPS) + 1  # Wan2.2 needs +1 frame
                        node_data["inputs"]["length"] = frames
                        print(f"[INFO] Set video length: {video_length_seconds}s ({frames-1}+1 frames at {config.VIDEO_FPS}fps)")
                        print(f"[INFO] Set dimensions: {width}x{height} ({config.VIDEO_ASPECT_RATIO} aspect ratio)")
                    else:
                        node_data["inputs"]["length"] = frames
                # For MiniMaxH3ImageToVideo - use table dimensions from config
                elif node_type == "MiniMaxH3ImageToVideo" and len(widgets) >= 2:
                    node_data["inputs"]["width"] = width
                    node_data["inputs"]["height"] = height
                    node_data["inputs"]["batch_size"] = widgets[3] if len(widgets) >= 4 else 1
                # For CLIPLoader
                elif node_type == "CLIPLoader" and len(widgets) >= 3:
                    node_data["inputs"]["clip_name1"] = widgets[0]
                    node_data["inputs"]["clip_name2"] = widgets[1]
                    node_data["inputs"]["type"] = widgets[2]
                # For VAELoader
                elif node_type == "VAELoader" and len(widgets) >= 1:
                    node_data["inputs"]["vae_name"] = widgets[0]
                # For UNETLoader
                elif node_type == "UNETLoader" and len(widgets) >= 1:
                    node_data["inputs"]["unet_name"] = widgets[0]
                    if len(widgets) >= 2:
                        node_data["inputs"]["weight_dtype"] = widgets[1]
                # For UnetLoaderGGUF
                elif node_type == "UnetLoaderGGUF" and len(widgets) >= 1:
                    node_data["inputs"]["unet_name"] = widgets[0]
                # For LoraLoaderModelOnly
                elif node_type == "LoraLoaderModelOnly" and len(widgets) >= 2:
                    node_data["inputs"]["lora_name"] = widgets[0]
                    node_data["inputs"]["strength_model"] = widgets[1]
                # For ModelSamplingSD3
                elif node_type == "ModelSamplingSD3" and len(widgets) >= 1:
                    node_data["inputs"]["shift"] = widgets[0]
                # For CreateVideo
                elif node_type == "CreateVideo" and len(widgets) >= 1:
                    node_data["inputs"]["fps"] = widgets[0]
                # For KSamplerAdvanced - skip this one, we'll handle it differently below
                elif node_type != "KSamplerAdvanced":
                    # For other simple nodes, just pass the widgets_values array
                    node_data["inputs"]["widgets_values"] = widgets

            # Special handling for KSamplerAdvanced - map by input definition
            if node.get("type") == "KSamplerAdvanced" and "widgets_values" in node:
                # Map widgets to inputs based on the node's input definitions
                if "inputs" in node:
                    widget_idx = 0
                    for input_def in node["inputs"]:
                        input_name = input_def["name"]
                        # Skip if this input has a link (connected to another node)
                        if "link" in input_def and input_def["link"] is not None:
                            continue
                        # Otherwise, use the next widget value
                        if widget_idx < len(node["widgets_values"]):
                            node_data["inputs"][input_name] = node["widgets_values"][widget_idx]
                            widget_idx += 1

            api_format[node_id] = node_data

        return api_format
    else:
        # Already in API format - set dimensions and video length
        wf = copy.deepcopy(workflow)

        # Set dimensions in Wan nodes dynamically (supports multiple variants)
        updated_nodes = []
        wan_candidates = [
            "WanImageToVideo", 
            "WanFirstLastFrameToVideo",
            "WanVideoTextToVideo", 
            "WanVideoFirstLastFrameToVideo",
            "WanVideoSampler", 
            "WanSampler", 
            "WanVideoGenerator",
            "WanVideoGeneratorHigh",
            "WanVideoGeneratorLow"
        ]
        
        for node_id, node in wf.items():
            # Check if node has class_type to avoid errors
            if isinstance(node, dict) and 'class_type' in node:
                class_type = node.get('class_type')
                is_minimax_node = isinstance(class_type, str) and "MiniMaxH3" in class_type
                if class_type in wan_candidates or (isinstance(class_type, str) and ("Wan" in class_type or is_minimax_node)):
                    old_w = node['inputs'].get('width', 'unknown')
                    old_h = node['inputs'].get('height', 'unknown')
                    node['inputs']['width'] = width
                    node['inputs']['height'] = height
                    updated_nodes.append(node_id)
                    logger.info(f"[RESOLUTION] Updated node {node_id} ({class_type}): {old_w}x{old_h} -> {width}x{height}")

                    # Set video length if specified
                    # MiniMax H3 workflows compute frame count via their own math node
                    if video_length_seconds and not is_minimax_node:
                        frames = int(video_length_seconds * config.VIDEO_FPS) + 1  # Wan2.2 needs +1 frame
                        node['inputs']['length'] = frames
                        logger.info(f"[RESOLUTION] Set video length for {node_id}: {video_length_seconds}s ({frames-1}+1 frames)")


        if not updated_nodes:
            logger.warning(f"[RESOLUTION] No Wan nodes found in workflow for resolution injection! Candidates searched: {wan_candidates}")
        else:
            logger.info(f"[RESOLUTION] Successfully updated {len(updated_nodes)} nodes: {updated_nodes}")


        return wf

def compile_workflow(template, shot, video_length_seconds=None, workflow_config=None,
                     reference_images=None, reference_audios=None, reference_videos=None):

    wf = copy.deepcopy(template)

    # Get workflow settings for node IDs
    if not workflow_config:
        work_name = getattr(config, 'VIDEO_WORKFLOW', 'default')
        workflow_config = getattr(config, 'VIDEO_WORKFLOWS', {}).get(work_name, None)

    load_image_node_id = None
    load_image_last_node_id = None
    motion_prompt_node_id = None
    wan_video_node_id = None

    if workflow_config:
        load_image_node_id = workflow_config.get('load_image_node_id') or workflow_config.get('load_image_first_node_id')
        load_image_last_node_id = workflow_config.get('load_image_last_node_id')
        motion_prompt_node_id = workflow_config.get('motion_prompt_node_id')
        wan_video_node_id = workflow_config.get('wan_video_node_id')

    # Resolve missing nodes by class type instead of hardcoded global IDs
    if motion_prompt_node_id and motion_prompt_node_id not in wf:
        logger.warning(f"[WORKFLOW] Configured motion prompt node '{motion_prompt_node_id}' not found in workflow - resolving by class type")
        motion_prompt_node_id = None
    if not motion_prompt_node_id:
        for node_id, node in wf.items():
            if isinstance(node, dict) and node.get("class_type") == "CLIPTextEncode":
                motion_prompt_node_id = node_id
                logger.warning(f"[WORKFLOW] Using class-type fallback for motion prompt node: {node_id}")
                break
        if not motion_prompt_node_id:
            logger.warning("[WORKFLOW] No motion prompt node found (CLIPTextEncode or tagged [prompt]) - shot motion prompt will NOT be injected")

    if load_image_node_id and load_image_node_id not in wf:
        logger.warning(f"[WORKFLOW] Configured image node '{load_image_node_id}' not found in workflow - will resolve by class type")
        load_image_node_id = None

    if video_length_seconds and not wan_video_node_id:
        logger.warning("[WORKFLOW] No video node detected for this workflow - video length will not be set")

    # ==========================================
    # PER-SHOT CLIP DURATION
    # ==========================================
    # Prefer the shot's own duration (chosen by the shot planner) over the
    # global default. Workflows opt in via a discovered [duration] node
    # (MiniMax H3 seconds input) or explicit min/max_duration limits; other
    # workflows keep the fixed video_length_seconds default.
    default_duration = video_length_seconds or getattr(config, 'DEFAULT_SHOT_LENGTH', 5)
    try:
        shot_duration = float(shot.get('duration') or default_duration)
    except (TypeError, ValueError):
        shot_duration = float(default_duration)

    duration_node_id = workflow_config.get('duration_node_id') if workflow_config else None
    workflow_supports_per_shot = bool(duration_node_id) or bool(
        workflow_config and (workflow_config.get('min_duration') or workflow_config.get('max_duration'))
    )

    if workflow_supports_per_shot:
        wf_min = workflow_config.get('min_duration') if workflow_config else None
        wf_max = workflow_config.get('max_duration') if workflow_config else None
        if wf_min:
            shot_duration = max(float(wf_min), shot_duration)
        if wf_max:
            shot_duration = min(float(wf_max), shot_duration)
        logger.info(f"[DURATION] Shot {shot.get('index', '?')}: clip duration {shot_duration:g}s")
    else:
        shot_duration = float(default_duration)

    # Inject the seconds value into the workflow's [duration] node
    # (e.g. the MiniMax H3 PrimitiveFloat feeding its frame-count math node)
    if duration_node_id and duration_node_id in wf:
        try:
            wf[duration_node_id]["inputs"]["value"] = float(shot_duration)
            logger.info(f"[DURATION] Set duration node '{duration_node_id}' to {shot_duration:g}s")
        except (KeyError, TypeError) as e:
            logger.warning(f"[DURATION] Could not set duration node '{duration_node_id}': {e}")

    # Determine the prompt input name of the motion prompt node
    # (MiniMax H3 nodes use "prompt" instead of the usual "text"; the R2V
    # template's PrimitiveStringMultiline prompt node uses "value")
    prompt_input_name = "text"
    if motion_prompt_node_id and motion_prompt_node_id in wf:
        target_inputs = wf[motion_prompt_node_id].get("inputs", {})
        if "prompt" in target_inputs and "text" not in target_inputs:
            prompt_input_name = "prompt"
        elif "value" in target_inputs and "text" not in target_inputs and "prompt" not in target_inputs:
            prompt_input_name = "value"

    # Inject motion prompt (will be enhanced with trigger keywords below)
    # Resolve the effective prompt: per-shot override > DEFAULT_PROMPT_MODE,
    # with fallback to motion_prompt when no video_prompt exists
    base_motion_prompt = shot.get("motion_prompt", "")
    use_video_prompt = False
    shot_prompt_type = shot.get('prompt_type')
    shot_video_prompt = (shot.get('video_prompt') or '').strip()
    if shot_video_prompt:
        if shot_prompt_type == 'video':
            base_motion_prompt = shot_video_prompt
            use_video_prompt = True
        elif shot_prompt_type is None and getattr(config, 'DEFAULT_PROMPT_MODE', 'video') == 'video':
            base_motion_prompt = shot_video_prompt
            use_video_prompt = True
    if use_video_prompt:
        logger.info(f"[VIDEO PROMPT] Using detailed video_prompt for shot {shot.get('index', '?')} ({len(base_motion_prompt)} chars)")

    # ==========================================
    # APPEND IMAGE PROMPT TO MOTION PROMPT
    # ==========================================
    # If enabled, append image_prompt to motion_prompt to give video AI more context
    # Skip this for shots from prompt files (user already provided their prompts)
    # and for video_prompt (the H3 format already anchors the first-frame image)
    from_prompt_file = shot.get("from_prompt_file", False)

    if getattr(config, 'APPEND_IMAGE_TO_MOTION_PROMPT', False) and not from_prompt_file and not use_video_prompt:
        image_prompt = shot.get("image_prompt", "")
        if image_prompt:
            append_position = getattr(config, 'IMAGE_PROMPT_APPEND_POSITION', 'end')
            if append_position == 'start':
                # Image prompt first, then motion prompt
                base_motion_prompt = f"{image_prompt}. {base_motion_prompt}"
                print(f"\n[IMAGE->MOTION] Appended image_prompt at START (total length: {len(base_motion_prompt)} chars)")
            else:
                # Motion prompt first, then image prompt (default)
                base_motion_prompt = f"{base_motion_prompt}. {image_prompt}"
                print(f"\n[IMAGE->MOTION] Appended image_prompt at END (total length: {len(base_motion_prompt)} chars)")
            logger.info(f"Image prompt appended to motion prompt at position: {append_position}")
    elif from_prompt_file:
        logger.debug("Skipping image_prompt appending - shot from prompt file")

    # ==========================================
    # MULTI-CAMERA LORA SYSTEM
    # ==========================================
    # Parse camera field - can be:
    # - Single camera as string: "drone"
    # - Multiple cameras as comma-separated string: "drone, zoom"
    # - Multiple cameras as list: ["drone", "zoom"]

    camera_field = shot.get("camera", "default")
    camera_types = []

    if isinstance(camera_field, list):
        # Already a list
        camera_types = [c.lower().strip() for c in camera_field]
    elif isinstance(camera_field, str):
        # Split by comma if present
        if ',' in camera_field:
            camera_types = [c.lower().strip() for c in camera_field.split(',')]
        else:
            camera_types = [camera_field.lower().strip()]
    else:
        # Fallback to default
        camera_types = ["default"]

    lora_mapping = config.CAMERA_LORA_MAPPING
    lora_nodes = getattr(config, 'LORA_NODES', [])

    # Collect all trigger keywords from all cameras
    all_trigger_keywords = []

    # Process each camera type and assign to LORA_NODES pairs sequentially
    for camera_index, camera_type in enumerate(camera_types):
        if not camera_type:
            continue

        # Skip if we've run out of available node pairs
        if camera_index >= len(lora_nodes):
            print(f"[WARN] Camera '{camera_type}' skipped - no available LoRA node pairs (max 4 cameras)")
            continue

        # Get the node pair for this camera
        node_pair = lora_nodes[camera_index]
        high_noise_node_id = node_pair.get("HIGH_NOISE_LORA_NODE_ID")
        low_noise_node_id = node_pair.get("LOW_NOISE_LORA_NODE_ID")

        # Find matching camera configuration
        camera_config = None

        # Try exact match first
        if camera_type in lora_mapping:
            camera_config = lora_mapping[camera_type]
        else:
            # Try partial match
            for key, value in lora_mapping.items():
                if key != "default" and key in camera_type:
                    camera_config = value
                    break

            # Fall back to default
            if camera_config is None:
                camera_config = lora_mapping.get("default", {})

        if not isinstance(camera_config, dict):
            continue

        # Get LoRA configuration for this camera
        trigger_keyword = camera_config.get("trigger_keyword", "")
        high_noise_lora = camera_config.get("high_noise_lora")
        low_noise_lora = camera_config.get("low_noise_lora")
        strength_low = camera_config.get("strength_low")
        strength_high = camera_config.get("strength_high")

        # Collect trigger keyword
        if trigger_keyword:
            all_trigger_keywords.append(trigger_keyword)

        # Use global defaults if camera-specific strengths not provided
        if strength_low is None:
            strength_low = getattr(config, 'LORA_STRENGTH_LOW', 0.8)
        if strength_high is None:
            strength_high = getattr(config, 'LORA_STRENGTH_HIGH', 0.8)

        print(f"\n[LORA] Processing camera {camera_index + 1}/{len(camera_types)}: '{camera_type}' -> Pair {camera_index}")

        # Update low noise LoRA node if configured
        if low_noise_node_id and low_noise_lora:
            if low_noise_node_id in wf:
                old_lora = wf[low_noise_node_id]["inputs"].get("lora_name", "")
                old_strength = wf[low_noise_node_id]["inputs"].get("strength_model", "")

                wf[low_noise_node_id]["inputs"]["lora_name"] = low_noise_lora
                wf[low_noise_node_id]["inputs"]["strength_model"] = strength_low

                print(f"  Low Node {low_noise_node_id}: {low_noise_lora} (strength: {strength_low})")
                if old_lora and old_lora != low_noise_lora:
                    print(f"    (was: {old_lora})")
        elif low_noise_lora == "":
            print(f"  Low Node {low_noise_node_id}: SKIPPED (empty filename)")

        # Update high noise LoRA node if configured
        if high_noise_node_id and high_noise_lora:
            if high_noise_node_id in wf:
                old_lora = wf[high_noise_node_id]["inputs"].get("lora_name", "")
                old_strength = wf[high_noise_node_id]["inputs"].get("strength_model", "")

                wf[high_noise_node_id]["inputs"]["lora_name"] = high_noise_lora
                wf[high_noise_node_id]["inputs"]["strength_model"] = strength_high

                print(f"  High Node {high_noise_node_id}: {high_noise_lora} (strength: {strength_high})")
                if old_lora and old_lora != high_noise_lora:
                    print(f"    (was: {old_lora})")
        elif high_noise_lora == "":
            print(f"  High Node {high_noise_node_id}: SKIPPED (empty filename)")

    # Append all trigger keywords to motion prompt
    # (skipped for video_prompt - the H3 format stays structured and the
    # MiniMax workflow does not use the Wan camera LoRA system)
    if all_trigger_keywords and not use_video_prompt:
        enhanced_prompt = base_motion_prompt
        for keyword in all_trigger_keywords:
            if keyword and keyword not in enhanced_prompt:
                enhanced_prompt += f", {keyword}"

        # Inject enhanced motion prompt
        if motion_prompt_node_id and motion_prompt_node_id in wf:
            wf[motion_prompt_node_id]["inputs"][prompt_input_name] = enhanced_prompt

        print(f"\n[TRIGGERS] Added: {', '.join(all_trigger_keywords)}")

    # Inject base motion prompt if no triggers
    elif motion_prompt_node_id and motion_prompt_node_id in wf and base_motion_prompt:
        wf[motion_prompt_node_id]["inputs"][prompt_input_name] = base_motion_prompt

    # ==========================================
    # REFERENCE-TO-VIDEO (R2V) REFERENCE SLOTS
    # ==========================================
    # Ordered reference images fill the [ref_N] slots; unfilled slots are
    # simply not attached (their LoadImage node + link are pruned from the
    # submission — the workflow/node handles omitted ref inputs).
    is_ref2video = bool((workflow_config or {}).get("is_ref2video"))
    ref_node_ids = (workflow_config or {}).get("reference_image_node_ids") or []

    if is_ref2video and ref_node_ids:
        from core.comfy_client import prepare_comfyui_input_image
        r2v_gen_node_ids = [nid for nid, n in wf.items()
                            if isinstance(n, dict) and n.get("class_type") == "MiniMaxH3ReferenceToVideo"]
        attached = 0
        for i, ref_path in enumerate(reference_images or []):
            if i >= len(ref_node_ids):
                logger.warning(f"[R2V] {len(ref_node_ids)} ref slots wired; dropping extra ref: {ref_path}")
                break
            wf[ref_node_ids[i]]["inputs"]["image"] = prepare_comfyui_input_image(ref_path)
            attached += 1
        for i in range(attached, len(ref_node_ids)):
            for gen_nid in r2v_gen_node_ids:
                wf[gen_nid].get("inputs", {}).pop(f"ref_images.ref_image_{i}", None)
            wf.pop(ref_node_ids[i], None)
        if reference_images:
            logger.info(f"[R2V] Attached {attached} reference image(s) into {len(ref_node_ids)} wired slots")

    # ==========================================
    # R2V AUDIO REFERENCE SLOTS (Phase 5 voice attachment)
    # ==========================================
    # [ref_audio_N]-tagged loaders fill from reference_audios (a character
    # voice reference or dialogue-line audio); unfilled slots are pruned like
    # image slots. The H3 node gains ref_audios.ref_audio_N inputs only in its
    # updated build — when the workflow carries no [ref_audio_N] nodes, an
    # attachment request logs and is skipped cleanly.
    is_ref2video_for_audio = bool((workflow_config or {}).get("is_ref2video"))
    ref_audio_node_ids = (workflow_config or {}).get("reference_audio_node_ids") or []
    if is_ref2video_for_audio and (reference_audios or reference_videos):
        if not ref_audio_node_ids:
            logger.warning("[R2V] Audio/video reference attachments requested but this workflow "
                           "has no [ref_audio_N] slots wired yet (requires the updated MiniMax H3 "
                           "node) — skipping")
        else:
            from core.comfy_client import prepare_comfyui_input_file
            r2v_gen_node_ids = [nid for nid, n in wf.items()
                                if isinstance(n, dict) and n.get("class_type") == "MiniMaxH3ReferenceToVideo"]
            audio_attached = 0
            for i, audio_path in enumerate(reference_audios or []):
                if i >= len(ref_audio_node_ids):
                    logger.warning(f"[R2V] {len(ref_audio_node_ids)} audio ref slots wired; dropping extra: {audio_path}")
                    break
                wf[ref_audio_node_ids[i]]["inputs"]["audio"] = prepare_comfyui_input_file(audio_path)
                audio_attached += 1
            for i in range(audio_attached, len(ref_audio_node_ids)):
                for gen_nid in r2v_gen_node_ids:
                    wf[gen_nid].get("inputs", {}).pop(f"ref_audios.ref_audio_{i}", None)
                wf.pop(ref_audio_node_ids[i], None)
            logger.info(f"[R2V] Attached {audio_attached} audio reference(s) into {len(ref_audio_node_ids)} wired slots")

    # Inject image path to LoadImage node if available
    # (never for r2v — its LoadImage nodes are reference slots, not a first frame)
    if not is_ref2video and "image_path" in shot and shot["image_path"]:
        image_path = shot["image_path"]
        # Copy to ComfyUI input folder if needed and resolve relative path for LoadImage node
        from core.comfy_client import prepare_comfyui_input_image
        image_path_for_comfy = prepare_comfyui_input_image(image_path)

        if load_image_node_id and load_image_node_id in wf:
            wf[load_image_node_id]["inputs"]["image"] = image_path_for_comfy
        else:
            # Fallback: find node by class_type
            found = False
            for node_id, node in wf.items():
                if node.get("class_type") == "LoadImage":
                    node["inputs"]["image"] = image_path_for_comfy
                    logger.info(f"Auto-discovered LoadImage node at ID: {node_id}")
                    found = True
                    break
            if not found:
                logger.error("Could not find LoadImage node in workflow!")

        # First-last-frame (FLF) workflows: fill the last-frame loader too.
        # Standard shots carry a single frame, so an explicit last-frame image
        # on the shot wins and otherwise the shot image is reused — leaving
        # the template's placeholder filename in place would fail ComfyUI
        # prompt validation.
        if load_image_last_node_id and load_image_last_node_id in wf:
            last_frame_image = shot.get("last_frame_image_path") or image_path
            last_frame_for_comfy = prepare_comfyui_input_image(last_frame_image)
            wf[load_image_last_node_id]["inputs"]["image"] = last_frame_for_comfy
            if last_frame_image != image_path:
                logger.info(f"[FLF] Last frame node '{load_image_last_node_id}': {last_frame_for_comfy}")
            else:
                logger.info(f"[FLF] No distinct last frame for shot {shot.get('index', '?')} - reusing first frame in node '{load_image_last_node_id}'")

    # Set video length in WanImageToVideo node if specified
    if video_length_seconds and wan_video_node_id and wan_video_node_id in wf:
        # Per-shot durations only apply to workflows that opted in above;
        # fixed-length Wan workflows keep the caller's video_length_seconds
        length_seconds = shot_duration if workflow_supports_per_shot else video_length_seconds
        wan_node = wf[wan_video_node_id]
        # Check if it's API format (inputs has direct values) or UI format (has widgets_values)
        # Skip if "length" is a link to another node (e.g. MiniMax H3 computes it via a math node)
        if isinstance(wan_node.get("inputs", {}).get("length"), int):
            # API format - set length directly
            frames = int(length_seconds * config.VIDEO_FPS) + 1  # Wan2.2 needs +1 frame
            wan_node["inputs"]["length"] = frames
        elif "widgets_values" in wan_node["inputs"]:
            # UI format - update widgets_values array
            widgets = wan_node["inputs"]["widgets_values"]
            frames = int(length_seconds * config.VIDEO_FPS) + 1  # Wan2.2 needs +1 frame
            wan_node["inputs"]["widgets_values"] = [widgets[0], widgets[1], frames, widgets[3]]

    # Set video filename prefix to avoid collisions
    # Find SaveVideo node and set unique filename
    shot_idx = shot.get("index", 0)
    import time
    import uuid
    unique_id = f"{int(time.time() * 1000)}_{uuid.uuid4().hex[:8]}"
    video_filename_prefix = f"{unique_id}_shot_{shot_idx:03d}"

    for node_id, node in wf.items():
        if node.get("class_type") == "SaveVideo":
            # Set the filename prefix
            if "inputs" in node and "filename_prefix" in node["inputs"]:
                node["inputs"]["filename_prefix"] = video_filename_prefix
                logger.debug(f"Set video filename prefix for node {node_id}: {video_filename_prefix}")
            break

    return wf