# Staging Rules (blocking, eyelines, screen direction)

Every shot is generated as a separate clip. The video model has not seen the previous shot and does not know where anyone stood. If a prompt does not say where a person is, which way they face and what they look at, the model puts them in the center, facing the lens. Staging is therefore decided FIRST and written into every prompt.

## The `staging` field (write it before the prompts)

```json
"staging": {
  "camera_angle": "over-the-shoulder from behind Kael, looking at Rin",
  "subjects": [
    {"name": "Rin", "screen_position": "left", "facing": "screen-right", "eyeline": "Kael", "travel": "none"},
    {"name": "Kael", "screen_position": "right", "facing": "screen-left", "eyeline": "Rin", "travel": "none"}
  ],
  "background": "the open-water end of the pier, the ferry small in the fog",
  "light": "cool blue-grey dawn light, soft shadows, still even haze",
  "light_from": "behind-camera",
  "light_change": "",
  "end_state": "Rin still on the left, now gripping the door handle; Kael has not moved",
  "line_cross": "",
  "direct_address": false
}
```

- `subjects`: every character in the shot, by exact name. Include the off-screen partner of a conversation with `"screen_position": "off-screen"`.
- `screen_position`: `left`, `center`, `right` or `off-screen`, as the viewer sees the frame.
- `facing` (the body): `screen-left`, `screen-right`, `toward-camera` or `away-from-camera`.
- `eyeline`: the person, object or place they look at. Never `camera`, unless `direct_address` is true.
- `travel`: `none`, `screen-left`, `screen-right`, `toward-camera` or `away-from-camera`.
- `background`: what THIS camera angle sees behind the people. Only that; leave out what is behind the camera.
- `light`: the scene's light as color, hardness and air. Never name the source here (sun, moon, window, lamp): this text goes into every shot, also those that face away from it. Write it once and copy it word for word into every shot of the scene. Lit lamps that are in the picture belong in `background`.
- `light_from`: where that light comes from as THIS camera sees it: `behind-people` (the camera faces the source), `behind-camera` (it lights the people from the front), `screen-left`, `screen-right`, `overhead` or `even` (overcast, thick fog, no clear direction).
- `light_change`: empty, or the visible event that changes the light or the air ("the lamp goes out", "fog rolls in and hides the ferry").
- `end_state`: where everyone is when the clip ends. The next shot starts from here.
- `line_cross`: empty, or the visible reason why sides or direction change ("Rin walks past Kael to the window"). Someone who turns round and leaves DURING the shot keeps their opening `facing`, gets the new direction in `travel`, and the turn is described here.
- `direct_address`: true only when the scene has someone speak to the viewer (vlogger, presenter, selfie).

## Rules

1. **Plan the scene's floor first.** Read the scene's `blocking` and `action`. Decide who is on the left and who is on the right, and keep the camera on one side of the line between them for the whole scene. In a two-shot, a single and an over-the-shoulder, Rin on the left stays on the left and looks right.
2. **People look at each other.** In a conversation each person faces their partner, in profile or three-quarter view. In a close-up the partner is just outside the frame, so the eyes go to that side: a person who belongs on the left looks past the right edge of the frame.
3. **Travel is relative to the camera.** Never write "walks forward", "walks ahead" or "comes in": the model reads them as walking toward the lens. Write "walks away from the camera, seen from behind, toward the gate" or "walks toward screen right in profile".
4. **Choose the side of the body the story needs.** Leaving, entering a place, following, approaching something in the distance: from behind, camera following. Arriving, being chased, a reveal of the face: from the front. Traveling with someone: in profile, camera alongside.
5. **Direction holds across cuts.** Someone moving toward screen right keeps moving toward screen right in the next shot. To change it, show the turn, or cut to a neutral shot in between (straight from behind, a detail), and say so in `line_cross`.
6. **Start where the last shot ended.** The opening positions of a shot match the previous shot's `end_state`: same place, same pose, same hand holding the same object. The first shot of a scene opens from the scene's `blocking`.
7. **Write it in the prompts.** `image_prompt` (which may be rendered as the first frame) and the opening of `[Shot 1]` in `video_prompt` both state each person's place in the frame, the way they face and what they look at. Every later sub-shot that changes the angle states them again. If a person is seen from behind, say that their face is not visible.
8. **Reference sheets show appearance, not pose.** Character sheets are posed toward the lens. Take the face and clothing from them, never the stance or the gaze.

Weak: `Rin and Kael argue in the kitchen. Kael walks forward and leaves.`
Strong: `Rin stands on the left of the frame in profile, facing right, her eyes on Kael. Kael stands on the right, facing her. He breaks eye contact, turns his back to the camera and walks away from it toward the open door in the background, seen from behind; Rin's eyes follow him.`

9. **The background turns with the camera.** Before the first shot, note what lies in each direction of the set. A reverse angle looks the other way: if the ferry is behind Kael, the shot onto Rin shows what is behind Rin, and the ferry is not mentioned anywhere in that prompt, including the environment line of the subject definitions. Mentioning a thing, even to say it is absent, makes the model draw it.
10. **One light for the scene.** The sun and the lamps stay where they are; only the camera moves, so `light_from` turns with it: `behind-people` in one angle is `behind-camera` (or a side) in the reverse angle. Facing the source, people are rim-lit and darker; with the source behind the camera, they are lit from the front. Sky, haze and color stay the same in every shot.
11. **Name the sun only where it is in the picture.** The model draws every sun or moon it reads, even a "hidden" one. In a shot that does not face it, leave the word out of every field and every section of the prompt and describe the result: "soft cool light falls on her face from the front".
12. **Fog is still, and only where the scene has it.** If the scene does not mention fog, mist or haze, do not write any of these words: the air is clear. If it does, they are part of the environment: "still, even haze; the far houses are pale and soft-edged". Never let them drift, roll, swirl or rise, and never list them as an effect: the model renders that as steam coming off the ground. Only when moving fog is a story event, describe it in `light_change`.

## Cutting pattern for a conversation

Two-shot that shows who is where → over-the-shoulder onto the first speaker → matching over-the-shoulder onto the other → singles as it gets tense → a reaction of the listener. All from the same side of the line. Repeating a static or slow-push camera is right here: matching angles are what make the exchange readable.

## `continues_from_previous`

Set it to true only when this shot is the SAME camera take carried on: same angle, same framing, no cut, starting on the exact last frame of the previous shot. The pipeline then starts the clip from that frame. A new angle on the same action is a cut: set false and match the previous `end_state`. The first shot of a scene is always false.
