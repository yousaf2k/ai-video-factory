"""
Video filename helper shared by the web generation service.
"""
import os
import re
import glob


def generate_unique_video_filename(videos_dir, shot_idx):
    """
    Generate a unique video filename based on shot index.
    Uses numbered versions (shot_001_001.mp4, shot_001_002.mp4, etc.)
    to match the image generation logic.

    Args:
        videos_dir: Directory where videos are stored
        shot_idx: Shot index (1-based)

    Returns:
        tuple: (video_filename, video_save_path)
    """
    # Scans for existing files like shot_001_001.mp4, shot_001_002.mp4, etc.
    pattern = os.path.join(videos_dir, f"shot_{shot_idx:03d}_*.mp4")
    existing_files = glob.glob(pattern)

    max_version = 0
    version_re = re.compile(rf"shot_{shot_idx:03d}_(\d+)\.mp4$")

    for filepath in existing_files:
        filename = os.path.basename(filepath)
        match = version_re.match(filename)
        if match:
            version = int(match.group(1))
            max_version = max(max_version, version)

    next_version = max_version + 1
    video_filename = f"shot_{shot_idx:03d}_{next_version:03d}.mp4"
    video_save_path = os.path.join(videos_dir, video_filename)

    return video_filename, video_save_path
