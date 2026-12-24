---
name: review-shots
description: Use when the user asks to review, check, inspect or QA the shots/videos of a project (all of them or specific ones) and get a report of what is wrong, with the option to fix and re-render the bad shots.
---

# Review shots, report, then fix on approval

## 1. Review
Call `review_shots` for the active project.
- "review all shots" → no `shots` argument.
- "check shots 3, 5 and 8 to 10" → `shots: ["3", "5", "8-10"]`; "check scene 2" → `scene_id: "2"`.
- Something specific to look for ("check the faces") → `focus`.

It looks at the video frames itself. Do not call `get_shot` or `view_image` per
shot first; use them only when the user questions a finding.

## 2. Report
Write the report from the tool result, nothing added:
- One line of totals: reviewed, good, minor issues, need a fix, failed.
- A table for the shots with issues: Shot | Severity | Problem | Planned fix.
- `video_not_seen_shots`: say these were judged from their prompts only.
- `not_rendered_shots`: say they have no video yet.
- `notes` (e.g. dialogue no shot speaks), if any.
- The audio was not reviewed; say so once.
- The path of the full report (`report_file`).

## 3. Ask, then stop
End the turn with one question: should these shots be fixed by updating their
prompts and re-rendering the videos: all of them, only some, or none? Change and
queue nothing in this turn.

Issues with cause `reference` are not part of that offer. The character,
background or prop sheet is wrong, so offer to regenerate that sheet first
(`generate_character_reference`, `generate_scene_background`,
`generate_prop_reference`).

## 4. Fix what was approved
Call `fix_reviewed_shots` with the `report_id`:
- "yes, all" → no `shots` argument (every shot marked as needing a fix).
- "only 3 and 5" → `shots: ["3", "5"]`. Shots with only minor issues must be named.
- "just update the prompts" → `regenerate: false`.
- Wishes about the fix ("make her run faster") → `instructions`.

It rewrites the prompts, keeps the scripted speech, and queues the renders (the
still first, when that was wrong).

## 5. Tell the user what happened
Per shot: what changed in the prompt and what was queued; for every skipped or
failed shot, its `reason`. Mention `continuing_shots_to_rerender` if present and
ask whether to render those too. Progress is on the Queue page. The old prompts
are kept in the report file, and old renders stay available as takes.
Offer to review the shots again once they are rendered.
