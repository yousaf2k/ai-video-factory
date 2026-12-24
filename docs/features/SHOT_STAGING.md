# Shot Staging and Clip Continuity

Every shot is rendered as its own clip, so the video model never sees the clip before it. Staging tells it where people stand, which way they face, what they look at and where they move, so that the clips cut together.

## How it works

1. **Scene stage.** Each scene has a `blocking` text: a floor plan with sides, landmarks, movement and end positions. Edit it on the scene card before planning shots.
2. **Shot stage.** The shots director fills a `staging` object for every shot before it writes the prompts. The rules are in `directors/shots/base/staging_rules.md`, which all four base directors include.
3. **Check.** `core/staging.py` looks for characters who swap sides, reverse direction, look into the lens, face away from the person they look at, or have no staging. It also flags a reverse angle that repeats the background of the angle it reverses, light that differs from the rest of the scene, light behind the people in both of two opposite angles, a sun or moon named in a shot that does not face it, and fog that moves (it renders as steam). Shots with a problem go back to the LLM once. A fix that changes a dialogue line or breaks the prompt format is rejected.
4. **Prompt.** The staging is written as an `Opening staging: ...` sentence after `[Shot 1]` in `video_prompt`. It is ordinary prompt text and can be edited.

Background sheets made with the 2x2 grid include the reverse view, which reverse angles need. Regenerate older sheets to get it.

`light` holds the scene's color, hardness and air without naming a source; `light_from` says where it comes from for that camera angle. `light_change` explains a visible change of light, and is also where moving fog is allowed.

`line_cross` explains an intended change of side or direction. `direct_address: true` allows looking into the camera (vlogs, presenters).

## Clips that continue the previous one

A shot with `continues_from_previous: true` is the same camera take carried on. At render time (`core/shot_continuity.py`) it starts on the last frame of the previous clip:

| Project type | What happens |
|---|---|
| `i2v` | The frame replaces the shot's own image as first frame, for that render only |
| `r2v` | The frame is attached after the reference sheets and declared the first frame of `[Shot 1]` |
| `t2v` | Not possible; the prompt's staging is all there is |

The queue holds such a shot until the previous clip is done. If that clip has no video, the shot renders without the frame and the log says so. Re-rendering a clip does not re-render the shot that continues it.

Turn it off with `SHOT_CONTINUITY=false` in `.env`. It needs `ffmpeg` on the PATH.

## Existing projects

Stored shots have no staging. Re-plan the shots to get it. To get `blocking` too, regenerate the scenes or type it on the scene card.
