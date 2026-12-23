"""
Project service - Wrapper around ProjectManager
"""
import sys
import os
from typing import List, Dict, Any, Optional

# Add parent directory to path to import core modules
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "../../.."))

from core.project_manager import ProjectManager
from core import json_atomic
from web_ui.backend.models.project import (
    ProjectMetadata, ProjectDetail, ProjectListItem,
    CreateProjectRequest, UpdateProjectRequest
)
import json
import shutil
import subprocess

# Cache of probed media durations: {abs_path: (mtime, duration_seconds)}
_media_duration_cache: Dict[str, Any] = {}


def _resolve_project_media_path(project_dir: str, media_path: Optional[str]) -> Optional[str]:
    """Resolve a stored media path (output/projects/... or bare filename) to an existing absolute file."""
    if not media_path:
        return None
    candidates = []
    try:
        import config
        candidates.append(config.resolve_path(media_path))
    except Exception:
        pass
    normalized = media_path.replace('\\', '/')
    if 'projects/' in normalized:
        # e.g. output/projects/<id>/videos/file.mp4 -> <project_dir>/videos/file.mp4
        tail = normalized.split('projects/', 1)[1].split('/', 1)
        if len(tail) == 2:
            candidates.append(os.path.join(project_dir, tail[1]))
    candidates.append(os.path.join(project_dir, "videos", os.path.basename(media_path)))
    candidates.append(os.path.join(project_dir, os.path.basename(media_path)))
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def _probe_media_duration(path: str) -> Optional[float]:
    """Actual media duration in seconds via ffprobe, cached by path + mtime."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    cached = _media_duration_cache.get(path)
    if cached and cached[0] == mtime:
        return cached[1]
    ffprobe = shutil.which("ffprobe")
    if not ffprobe:
        return None
    try:
        result = subprocess.run(
            [ffprobe, "-v", "quiet", "-print_format", "json", "-show_format", path],
            capture_output=True, timeout=30,
        )
        data = json.loads(result.stdout.decode("utf-8", errors="replace") or "{}")
        duration = round(float(data["format"]["duration"]), 3)
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired):
        return None
    _media_duration_cache[path] = (mtime, duration)
    return duration


class ProjectService:
    """Service for project management operations"""

    def __init__(self, projects_dir: str = None):
        # Default to configured projects directory
        if projects_dir is None:
            import config
            projects_dir = getattr(config, 'ABS_PROJECTS_DIR', None)
            
            if projects_dir is None:
                # Fallback if config not loaded properly
                current_dir = os.path.dirname(os.path.abspath(__file__))
                project_root = os.path.dirname(os.path.dirname(os.path.dirname(current_dir)))
                projects_dir = os.path.join(project_root, "output", "projects")

        # Debug logging
        import logging
        logger = logging.getLogger(__name__)
        logger.info(f"ProjectService initialized with projects_dir: {projects_dir}")
        logger.info(f"Directory exists: {os.path.exists(projects_dir)}")
        print(f"[DEBUG] ProjectService projects_dir: {projects_dir}")
        print(f"[DEBUG] Directory exists: {os.path.exists(projects_dir)}")

        self.project_manager = ProjectManager(projects_dir)

    def list_projects(self) -> List[ProjectListItem]:
        """List all projects"""
        projects_data = self.project_manager.list_all_projects()
        
        result = []
        for meta in projects_data:
            project_id = meta.get("project_id")
            story = None
            if project_id:
                project_dir = self.project_manager.get_project_dir(project_id)
                story_path = os.path.join(project_dir, "story.json")
                if os.path.exists(story_path):
                    try:
                        with open(story_path, 'r', encoding='utf-8') as f:
                            story = json.load(f)
                    except Exception:
                        pass
            result.append(ProjectListItem.from_metadata(meta, story))
            
        return result

    def get_project(self, project_id: str) -> ProjectDetail:
        """Get project detail with story and shots"""
        meta = self.project_manager.load_project(project_id)

        # Load story if exists
        story = None
        project_dir = self.project_manager.get_project_dir(project_id)
        story_path = os.path.join(project_dir, "story.json")
        if os.path.exists(story_path):
            try:
                with open(story_path, 'r', encoding='utf-8') as f:
                    story = json.load(f)
            except Exception as e:
                import logging
                logger = logging.getLogger(__name__)
                logger.warning(f"Malformed story.json for project {project_id}: {e}")
                story = None

        # Load shots if exist
        shots = self.project_manager.get_shots(project_id)
        self._attach_media_durations(project_id, shots)

        # Auto-complete check
        if shots and not meta.get('completed', False):
            all_done = True
            for shot in shots:
                if shot.get('is_flfi2v'):
                    if not shot.get('meeting_video_rendered') or not shot.get('departure_video_rendered'):
                        all_done = False
                        break
                else:
                    if not shot.get('video_rendered'):
                        all_done = False
                        break
            if all_done:
                meta['completed'] = True
                from datetime import datetime
                meta['completed_at'] = datetime.now().isoformat()
                self.project_manager._save_meta(project_id, meta)

        return ProjectDetail.from_project_data(
            meta=meta,
            story=story,
            shots=shots
        )

    def _attach_media_durations(self, project_id: str, shots: List[Dict[str, Any]]) -> None:
        """Attach actual rendered-media durations (probed via ffprobe) to shot dicts.

        Adds video_duration / meeting_video_duration / departure_video_duration;
        the field is None when the file is missing or cannot be probed.
        """
        if not shots:
            return
        project_dir = self.project_manager.get_project_dir(project_id)
        for shot in shots:
            if not isinstance(shot, dict):
                continue
            for path_field, duration_field in (
                ('video_path', 'video_duration'),
                ('meeting_video_path', 'meeting_video_duration'),
                ('departure_video_path', 'departure_video_duration'),
            ):
                resolved = _resolve_project_media_path(project_dir, shot.get(path_field))
                shot[duration_field] = _probe_media_duration(resolved) if resolved else None

    def create_project(self, request: CreateProjectRequest) -> ProjectDetail:
        """Create a new project"""
        project_id, meta = self.project_manager.create_project(
            idea=request.idea,
            project_id=request.project_id,
            scene_director=request.scene_director,
            master_script_director=request.master_script_director,
            shots_director=request.shots_director,
            total_duration=request.total_duration,
            aspect_ratio=request.aspect_ratio,
            prompt_mode=request.prompt_mode,
            video_generation_type=request.video_generation_type,
            r2v_mode=request.r2v_mode,
            max_shot_duration=request.max_shot_duration
        )

        from web_ui.backend.models.story import ProjectType

        # Store project_type in metadata
        meta['project_type'] = request.project_type

        # Detect if this is a ThenVsNow or ASMR project
        is_then_vs_now = request.project_type == ProjectType.THEN_VS_NOW
        is_asmr = request.project_type == ProjectType.ASMR_GLASS_CUTTING

        if is_then_vs_now:
            # Use special story generation flow for ThenVsNow
            from core.story_engine import build_story_then_vs_now
            import logging
            logger = logging.getLogger(__name__)

            try:
                logger.info(f"Creating ThenVsNow project for movie: {request.idea}")
                print(f"[INFO] Creating ThenVsNow project for movie: {request.idea}")

                # Generate story with shots directly
                story_json = build_story_then_vs_now(
                    movie_name=request.idea,
                    director_name=request.scene_director or "then_vs_now/then_vs_now",
                    target_length=request.total_duration,
                    aspect_ratio=request.aspect_ratio
                )
                story = json.loads(story_json)

                # Extract shots from story (already generated)
                shots = story.pop('shots', [])

                # Save story.json
                project_dir = self.project_manager.get_project_dir(project_id)
                story_path = os.path.join(project_dir, "story.json")
                json_atomic.atomic_write_json(story_path, story)

                # Save shots.json directly (bypass shot planner)
                shots_path = os.path.join(project_dir, "shots.json")
                json_atomic.atomic_write_json(shots_path, shots)

                # Update metadata with story info
                meta['idea'] = story.get('title', request.idea)
                if 'total_duration' in story:
                    meta['total_duration'] = story['total_duration']

                # Mark steps as complete
                meta['steps']['story'] = True
                meta['steps']['scene_graph'] = True
                meta['steps']['shots'] = True

                # Update stats
                meta['stats']['total_shots'] = len(shots)

                # Save updated metadata
                self.project_manager._save_meta(project_id, meta)

                logger.info(f"ThenVsNow project created with {len(shots)} shots")
                print(f"[INFO] ThenVsNow project created with {len(shots)} shots")

            except Exception as e:
                logger.error(f"Failed to create ThenVsNow story: {e}")
                print(f"[ERROR] Failed to create ThenVsNow story: {e}")
                import traceback
                traceback.print_exc()
                # Continue with empty project

        elif is_asmr:
            # Use special story generation flow for ASMR Glass Cutting
            from core.story_engine import build_story_asmr_glass_cutting
            import logging
            logger = logging.getLogger(__name__)

            try:
                logger.info(f"Creating ASMR Glass Cutting project for: {request.idea}")
                print(f"[INFO] Creating ASMR Glass Cutting project for: {request.idea}")

                # Generate story with shots directly
                story_json = build_story_asmr_glass_cutting(
                    idea=request.idea,
                    director_name=request.scene_director or "asmr/asmr_glass_cutting",
                    shot_duration=5,  # Default 5 seconds per shot
                    aspect_ratio=request.aspect_ratio
                )
                story = json.loads(story_json)

                # Extract shots from story (already generated)
                shots = story.pop('shots', [])

                # Save story.json
                project_dir = self.project_manager.get_project_dir(project_id)
                story_path = os.path.join(project_dir, "story.json")
                json_atomic.atomic_write_json(story_path, story)

                # Save shots.json directly (bypass shot planner)
                shots_path = os.path.join(project_dir, "shots.json")
                json_atomic.atomic_write_json(shots_path, shots)

                # Update metadata with story info
                meta['idea'] = story.get('title', request.idea)
                if 'total_duration' in story:
                    meta['total_duration'] = story['total_duration']

                # Mark steps as complete
                meta['steps']['story'] = True
                meta['steps']['scene_graph'] = True
                meta['steps']['shots'] = True

                # Update stats
                meta['stats']['total_shots'] = len(shots)

                # Save updated metadata
                self.project_manager._save_meta(project_id, meta)

                logger.info(f"ASMR Glass Cutting project created with {len(shots)} shots")
                print(f"[INFO] ASMR Glass Cutting project created with {len(shots)} shots")

            except Exception as e:
                logger.error(f"Failed to create ASMR Glass Cutting story: {e}")
                print(f"[ERROR] Failed to create ASMR Glass Cutting story: {e}")
                import traceback
                traceback.print_exc()
                # Continue with empty project

        # Handle prompts file if provided
        if request.prompts_file:
            try:
                from core.prompts_parser import parse_prompts_file, prompts_to_shots, validate_and_fix_prompts
                import config

                # Resolve path
                resolved_prompts_file = config.resolve_path(request.prompts_file)

                # Parse and create shots
                prompts_data, overall_title = parse_prompts_file(resolved_prompts_file)
                prompts_data = validate_and_fix_prompts(prompts_data)
                shots = prompts_to_shots(prompts_data)

                # Update idea if overall_title found
                if overall_title:
                    meta['idea'] = overall_title

                # Mark steps as complete
                meta['steps']['story'] = True
                meta['steps']['scene_graph'] = True
                meta['steps']['shots'] = True
                meta['prompts_file'] = resolved_prompts_file

                # Calculate duration based on number of prompts (5 sec per prompt)
                calculated_duration = len(shots) * 5
                meta['total_duration'] = calculated_duration

                # Save shots
                self.project_manager.save_shots(project_id, shots)

                # Create dummy story.json
                project_dir = self.project_manager.get_project_dir(project_id)
                story_path = os.path.join(project_dir, "story.json")
                
                dummy_story = {
                    "title": overall_title or request.idea,
                    "style": "imported from prompts file",
                    "scenes": [
                        {
                            "index": 1,
                            "location": "N/A",
                            "characters": "N/A",
                            "action": "Imported from prompts file",
                            "emotion": "N/A",
                            "scene_duration": calculated_duration
                        }
                    ],
                    "total_duration": calculated_duration
                }
                
                json_atomic.atomic_write_json(story_path, dummy_story)
                # Save updated metadata
                self.project_manager._save_meta(project_id, meta)

            except Exception as e:
                # Log error but don't fail project creation completely?
                # Actually, it's better to log it and maybe the user can retry story generation
                import logging
                logger = logging.getLogger(__name__)
                logger.error(f"Failed to process prompts file {request.prompts_file}: {e}")
                print(f"[ERROR] Failed to process prompts file: {e}")

        # Persist project_type for documentary/movie projects — the
        # ThenVsNow/ASMR branches save meta themselves; without this the
        # type only ever existed in the response body, not on disk.
        self.project_manager._save_meta(project_id, meta)

        return ProjectDetail.from_project_data(meta=meta)

    def update_project(self, project_id: str, request: UpdateProjectRequest) -> ProjectMetadata:
        """Update project metadata"""
        meta = self.project_manager.load_project(project_id)

        if request.idea is not None:
            meta['idea'] = request.idea

        if request.scene_director is not None:
            meta['scene_director'] = request.scene_director
            meta.pop('story_director', None)   # legacy keys from before the director rename
            meta.pop('story_agent', None)

        if request.master_script_director is not None:
            meta['master_script_director'] = request.master_script_director

        if request.shots_director is not None:
            meta['shots_director'] = request.shots_director
            meta.pop('shots_agent', None)  # legacy key from before the director rename

        if request.prompt_mode is not None:
            meta['prompt_mode'] = request.prompt_mode

        vgt_changed = False
        if request.video_generation_type is not None:
            old_vgt = meta.get('video_generation_type', 'i2v')
            vgt_changed = old_vgt != request.video_generation_type
            meta['video_generation_type'] = request.video_generation_type
            if vgt_changed:
                # Invalidate the generation service's cached type so queue
                # gating picks up the change immediately
                try:
                    from web_ui.backend.services.generation_service import get_generation_service
                    get_generation_service().invalidate_project_cache(project_id)
                except Exception:
                    pass

        if request.r2v_mode is not None:
            # Stored normalized; only meaningful while the project is r2v
            from core.shot_planner import normalize_r2v_mode
            meta['r2v_mode'] = (normalize_r2v_mode(request.r2v_mode)
                                if (meta.get('video_generation_type') or 'i2v') == 'r2v'
                                else None)

        if request.aspect_ratio is not None:
            meta['aspect_ratio'] = request.aspect_ratio

        if request.max_shot_duration is not None:
            meta['max_shot_duration'] = request.max_shot_duration

        if request.completed is not None:
            meta['completed'] = request.completed
            if request.completed:
                from datetime import datetime
                meta['completed_at'] = datetime.now().isoformat()

        self.project_manager._save_meta(project_id, meta)

        # Switching the visual-input strategy re-attaches shot references so the
        # change takes effect on existing shots immediately: r2v attaches
        # character sheets + scene backgrounds + prop sheets; i2v/t2v attach
        # character references only.
        if vgt_changed:
            import logging
            logger = logging.getLogger(__name__)
            try:
                if (meta.get('video_generation_type') or 'i2v') == 'r2v':
                    updated = self.project_manager.sync_shot_video_refs(project_id)
                else:
                    updated = self.project_manager.sync_character_asset_refs(project_id)
                logger.info(f"Re-synced references on {updated} shot(s) after video generation type change for {project_id}")
            except Exception as sync_err:
                logger.warning(f"Could not sync shot references after video generation type change for {project_id}: {sync_err}")

        return ProjectMetadata(**meta)

    def delete_project(self, project_id: str) -> bool:
        """Delete a project and all its files"""
        import shutil
        project_dir = self.project_manager.get_project_dir(project_id)

        if os.path.exists(project_dir):
            shutil.rmtree(project_dir)
            return True
        return False

    def duplicate_project(self, project_id: str, new_project_id: Optional[str] = None) -> ProjectDetail:
        """Duplicate a project"""
        import shutil
        from datetime import datetime

        old_project_dir = self.project_manager.get_project_dir(project_id)

        # Create new project
        meta = self.project_manager.load_project(project_id)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        new_project_id = new_project_id or f"project_{timestamp}"

        new_project_dir = self.project_manager.get_project_dir(new_project_id)
        shutil.copytree(old_project_dir, new_project_dir)

        # Update metadata
        new_meta = meta.copy()
        new_meta['project_id'] = new_project_id
        new_meta['timestamp'] = timestamp
        new_meta['started_at'] = datetime.now().isoformat()
        new_meta['completed'] = False
        new_meta['completed_at'] = None
        new_meta['steps'] = {
            'story': False,
            'scene_graph': False,
            'shots': False,
            'images': False,
            'videos': False,
            'narration': False
        }
        new_meta['stats'] = {
            'total_shots': 0,
            'images_generated': 0,
            'videos_rendered': 0,
            'narration_generated': False
        }

        # Reset shot status in shots.json (atomic write; the copy is a fresh
        # project dir with a single writer, so no lock is needed)
        shots_path = os.path.join(new_project_dir, "shots.json")
        if os.path.exists(shots_path):
            shots = json_atomic.read_json(shots_path, default=[])
            for shot in shots:
                shot['image_generated'] = False
                shot['video_rendered'] = False
            json_atomic.atomic_write_json(shots_path, shots)

        self.project_manager._save_meta(new_project_id, new_meta)

        return self.get_project(new_project_id)

    def get_project_dir(self, project_id: str) -> str:
        """Get project directory path"""
        return self.project_manager.get_project_dir(project_id)

    def get_images_dir(self, project_id: str) -> str:
        """Get images directory for project"""
        return self.project_manager.get_images_dir(project_id)

    def get_videos_dir(self, project_id: str) -> str:
        """Get videos directory for project"""
        return self.project_manager.get_videos_dir(project_id)

    async def upload_thumbnail(self, project_id: str, file: Any, is_poster: bool = False, aspect_ratio: str = "16:9") -> str:
        """Upload and register a project thumbnail"""
        import time
        import os
        
        # Determine filename and destination
        ext = os.path.splitext(file.filename or "")[1] or ".png"
        prefix = "uploaded_poster_thumbnail" if is_poster else "uploaded_thumbnail"
        timestamp = int(time.time())
        filename = f"{prefix}_{aspect_ratio.replace(':', '_')}_{timestamp}{ext}"
        
        images_dir = self.get_images_dir(project_id)
        os.makedirs(images_dir, exist_ok=True)
        dest_path = os.path.join(images_dir, filename)
        
        # Save file
        contents = await file.read()
        with open(dest_path, "wb") as f:
            f.write(contents)
            
        # Get relative path for metadata
        rel_path = self.project_manager.relativize_path(dest_path)
        
        # Update metadata safely
        def modify_meta(meta):
            if is_poster:
                if aspect_ratio == "16:9":
                    meta['poster_thumbnail_url'] = rel_path
                elif aspect_ratio == "9:16":
                    meta['poster_thumbnail_url_9_16'] = rel_path
                elif aspect_ratio == "21:8":
                    meta['poster_thumbnail_url_21_8'] = rel_path
            else:
                if aspect_ratio == "16:9":
                    meta['thumbnail_url'] = rel_path
                elif aspect_ratio == "9:16":
                    meta['thumbnail_url_9_16'] = rel_path
                elif aspect_ratio == "21:8":
                    meta['thumbnail_url_21_8'] = rel_path
                
        self.project_manager.update_meta_safely(project_id, modify_meta)
        
        return rel_path
