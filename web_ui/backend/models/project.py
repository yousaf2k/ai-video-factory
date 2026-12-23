"""
Pydantic models for project data
"""
from pydantic import BaseModel, Field, field_validator, model_validator
from typing import Optional, Dict, List, Any
from datetime import datetime

from core.story_stages import (MASTER_SCRIPT_DIRECTOR_KEY, MASTER_SCRIPT_HASH_KEY,
                               SCENE_DIRECTOR_KEY, normalize_director_keys,
                               scenes_are_stale)


class ProjectStep(BaseModel):
    """Progress steps for project"""
    script: bool = False
    story: bool = False
    scene_graph: bool = False
    shots: bool = False
    images: bool = False
    videos: bool = False
    narration: bool = False


class ProjectStats(BaseModel):
    """Statistics for project"""
    total_shots: int = 0
    images_generated: int = 0
    videos_rendered: int = 0
    narration_generated: bool = False


class ProjectMetadata(BaseModel):
    """Project metadata model"""
    project_id: str
    timestamp: str
    idea: str
    started_at: str
    completed: bool = False
    completed_at: Optional[str] = None
    scene_director: Optional[str] = Field(default=None, description="Scene director id (director type 'scenes')")
    master_script_director: Optional[str] = Field(default=None, description="Explicit master script director id; None resolves from the scene director's family")
    master_script_hash: Optional[str] = Field(default=None, description="Hash of the master script the scenes were last saved against")
    steps: ProjectStep = Field(default_factory=ProjectStep)
    stats: ProjectStats = Field(default_factory=ProjectStats)
    errors: Dict[str, str] = Field(default_factory=dict, description="Last failure per pipeline step (e.g. errors['story'], errors['script'])")
    aspect_ratio: str = "16:9"
    r2v_mode: Optional[str] = Field(default=None, description="Prompt mode for r2v projects: 'standard' (base MiniMax H3 full-reference format) or 'singularity' (enhanced format). Absent = standard.")

    model_config = {
        "extra": "allow"
    }


# Legacy pre-rename keys that are NOT director-role renames (story_director /
# story_agent are handled by story_stages.normalize_director_keys)
_LEGACY_DIRECTOR_KEYS = {
    'shots_agent': 'shots_director',
    'agent_config': 'director_config',
}


def _normalize_director_keys(meta: dict) -> dict:
    """Copy legacy pre-rename director keys to their new names when the new
    key is absent, so projects created before the rename still expose
    scene_director / shots_director / director_config."""
    normalize_director_keys(meta)
    for old, new in _LEGACY_DIRECTOR_KEYS.items():
        if new not in meta and old in meta:
            meta[new] = meta[old]
    return meta


def _infer_project_type(meta: dict) -> int:
    """Project type for list items. Metadata is authoritative (written at
    creation); older projects may lack it — infer from the scene director.
    story.json's project_type only exists for ThenVsNow/ASMR."""
    pt = meta.get('project_type')
    if pt is not None:
        return pt
    director = (meta.get(SCENE_DIRECTOR_KEY) or '').lower()
    if director.startswith('then_vs_now'):
        return 2
    if director.startswith('asmr'):
        return 4
    if director.startswith('movie'):
        return 3
    return 1  # documentary / default


class ProjectListItem(BaseModel):
    """Project item for list view"""
    project_id: str
    timestamp: str
    idea: str
    started_at: str
    completed: bool
    total_shots: int
    images_generated: int
    videos_rendered: int
    thumbnail_url: Optional[str] = None
    project_type: Optional[int] = None  # from metadata, inferred from story_director when absent
    story: Optional[Dict[str, Any]] = None

    @classmethod
    def from_metadata(cls, meta: dict, story: dict = None) -> "ProjectListItem":
        """Create from ProjectManager metadata dict"""
        meta = _normalize_director_keys(meta)
        return cls(
            project_id=meta.get("project_id", ""),
            timestamp=meta.get("timestamp", ""),
            idea=meta.get("idea", ""),
            started_at=meta.get("started_at", ""),
            completed=meta.get("completed", False),
            total_shots=meta.get("stats", {}).get("total_shots", 0),
            images_generated=meta.get("stats", {}).get("images_generated", 0),
            videos_rendered=meta.get("stats", {}).get("videos_rendered", 0),
            thumbnail_url=meta.get("thumbnail_url"),
            project_type=_infer_project_type(meta),
            story=story,
        )


class ProjectDetail(ProjectMetadata):
    """Full project detail with story and shots"""
    story: Optional[Dict[str, Any]] = None
    shots: Optional[List[Dict[str, Any]]] = None
    scenes_stale: bool = Field(default=False, description="Scenes exist but the master script changed since they were saved")

    model_config = {
        "extra": "allow"
    }

    @classmethod
    def from_project_data(cls, meta: dict, story: dict = None, shots: list = None) -> "ProjectDetail":
        """Create from ProjectManager data"""
        # Filter meta to only include fields in the model if Pydantic is strict
        # But with extra="allow", this should work
        meta = _normalize_director_keys(meta)
        return cls(
            **meta,
            story=story,
            shots=shots,
            scenes_stale=scenes_are_stale(meta, story)
        )


from web_ui.backend.models.story import ProjectType

class CreateProjectRequest(BaseModel):
    """Request to create a new project"""
    idea: str = Field(..., description="Video idea/prompt", min_length=1)
    project_id: Optional[str] = Field(default=None, description="Optional custom project ID")
    project_type: ProjectType = Field(default=ProjectType.DOCUMENTARY, description="Project Type (1=Documentary, 2=ThenVsNow, 3=Movie, 4=ASMR)")
    scene_director: str = Field(default="default", description="Scene director id (director type 'scenes')")
    master_script_director: Optional[str] = Field(default=None, description="Master script director id; omitted resolves from the scene director's family")
    shots_director: str = Field(default="default", description="Shots prompt director")
    story_director: Optional[str] = Field(default=None, description="DEPRECATED — old name of scene_director")
    prompt_mode: str = Field(default="video", description="Default prompt style for video generation: 'video' (timestamped H3 video_prompt) or 'motion' (motion_prompt)")
    video_generation_type: Optional[str] = Field(default=None, description="Visual input strategy setting (independent of project type): 't2v' (text to video), 'i2v' (image to video, default), 'r2v' (reference to video)")
    r2v_mode: Optional[str] = Field(default=None, description="Prompt mode for r2v projects: 'standard' or 'singularity' (enhanced MiniMax H3 Singularity format)")
    total_duration: Optional[int] = Field(default=None, description="Target video length in seconds")
    max_shot_duration: Optional[float] = Field(default=None, description="Max duration of a single shot in seconds (1-15). Leave unset for the planner default (15). Use e.g. 5 for fixed-length Wan 2.2 renders.")
    prompts_file: Optional[str] = Field(default=None, description="Path to a custom prompts file")
    aspect_ratio: str = Field(default="16:9", description="Video aspect ratio (16:9, 9:16, or 21:8)")

    @model_validator(mode='after')
    def _alias_story_director(self):
        # The scene director was called story_director before the master
        # script got its own director type; the old field still works, but
        # only when scene_director itself was not sent.
        if self.story_director and "scene_director" not in self.model_fields_set:
            self.scene_director = self.story_director
        return self

    @field_validator('aspect_ratio')
    @classmethod
    def validate_aspect_ratio(cls, v):
        if v not in ["16:9", "9:16", "21:8"]:
            raise ValueError("aspect_ratio must be '16:9', '9:16', or '21:8'")
        return v

    @field_validator('max_shot_duration')
    @classmethod
    def validate_max_shot_duration(cls, v):
        if v is None:
            return v
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError("max_shot_duration must be a number")
        if not (1 <= v <= 15):
            raise ValueError("max_shot_duration must be between 1 and 15 seconds")
        return v

    @field_validator('video_generation_type')
    @classmethod
    def validate_video_generation_type(cls, v):
        if v is not None and v not in ("t2v", "i2v", "r2v"):
            raise ValueError("video_generation_type must be 't2v', 'i2v' or 'r2v'")
        return v

    @field_validator('r2v_mode')
    @classmethod
    def validate_r2v_mode(cls, v):
        if v is not None and v not in ("standard", "singularity"):
            raise ValueError("r2v_mode must be 'standard' or 'singularity'")
        return v


class UpdateProjectRequest(BaseModel):
    """Request to update project metadata"""
    idea: Optional[str] = None
    completed: Optional[bool] = None
    scene_director: Optional[str] = None
    master_script_director: Optional[str] = None
    shots_director: Optional[str] = None
    story_director: Optional[str] = Field(default=None, description="DEPRECATED — old name of scene_director")
    prompt_mode: Optional[str] = Field(default=None, description="Default prompt style: 'video' or 'motion'")
    video_generation_type: Optional[str] = Field(default=None, description="Visual input strategy: 't2v', 'i2v' or 'r2v'")
    r2v_mode: Optional[str] = Field(default=None, description="Prompt mode for r2v projects: 'standard' or 'singularity'")

    @model_validator(mode='after')
    def _alias_story_director(self):
        if self.story_director and "scene_director" not in self.model_fields_set:
            self.scene_director = self.story_director
        return self

    @field_validator('prompt_mode')
    @classmethod
    def validate_prompt_mode(cls, v):
        if v is not None and v not in ["video", "motion"]:
            raise ValueError("prompt_mode must be 'video' or 'motion'")
        return v

    @field_validator('video_generation_type')
    @classmethod
    def validate_video_generation_type(cls, v):
        if v is not None and v not in ("t2v", "i2v", "r2v"):
            raise ValueError("video_generation_type must be 't2v', 'i2v' or 'r2v'")
        return v

    @field_validator('r2v_mode')
    @classmethod
    def validate_r2v_mode(cls, v):
        if v is not None and v not in ("standard", "singularity"):
            raise ValueError("r2v_mode must be 'standard' or 'singularity'")
        return v
    aspect_ratio: Optional[str] = Field(default=None, description="Video aspect ratio (16:9, 9:16, or 21:8)")
    max_shot_duration: Optional[float] = Field(default=None, description="Max duration of a single shot in seconds (1-15); applied only when provided")

    @field_validator('max_shot_duration')
    @classmethod
    def validate_max_shot_duration(cls, v):
        if v is None:
            return v
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise ValueError("max_shot_duration must be a number")
        if not (1 <= v <= 15):
            raise ValueError("max_shot_duration must be between 1 and 15 seconds")
        return v

    @field_validator('aspect_ratio')
    @classmethod
    def validate_aspect_ratio(cls, v):
        if v is not None and v not in ["16:9", "9:16", "21:8"]:
            raise ValueError("aspect_ratio must be '16:9', '9:16', or '21:8'")
        return v


class DuplicateProjectRequest(BaseModel):
    """Request to duplicate a project"""
    new_project_id: Optional[str] = None


class ResumeProjectRequest(BaseModel):
    """Request to resume from a specific step"""
    step: str = Field(..., description="Step to resume from (story, shots, images, videos, narration)")
