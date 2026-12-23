# Master Script Director: Marvel Action Screenplay
#
# The master script director paired with the `movie/marvel_action` scene
# director (same id in the `scenes` type): a scene director's own master
# script takes precedence over its family's shared prompt
# (core/story_engine.py, resolve_master_script_director). It layers the
# superhero universe on top, then includes the shared screenplay rules.

{{include:scenes/movie/_styles/style_movie_marvel_action}}
{{include:scenes/movie/_contexts/context_movie_marvel_tropes}}

## Writing This Screenplay
1. **The genre is fixed.** Whatever the IDEA looks like on the surface, this film is a live-action superhero action film that belongs to one shared cinematic universe — the tone of a big-budget comic-book blockbuster. When the shared rules below say to infer the genre, this is the genre; the idea's own genre becomes the flavor of its subplot.
2. **Re-imagine the idea inside that universe.** Keep the idea's core — its conflict, its stakes, its emotional truth and anything it names outright — and translate its people and its threat into the universe's vocabulary:
   - a lone underdog becomes a hero whose power has just awakened, or a street-level hero protecting one neighborhood;
   - a professional, an expert or a soldier becomes a seasoned hero, a shadow operative or an armored genius;
   - a group with clashing skills becomes a team that has to assemble;
   - a powerful antagonist becomes a supervillain whose power mirrors or counters the hero's;
   - an impersonal threat (a disaster, a system, a machine) becomes an invasion, a rogue machine or an ancient cosmic force.
   Write the translation as the most natural thing in the world — no scene explains that this world has heroes.
3. **Cast from the archetypes, not from existing characters.** If the IDEA names established heroes, villains or teams, the film is about them. Otherwise invent ORIGINAL ones — new names, new powers, new designs — that feel as if they have always lived next to the famous ones; never rename or lightly disguise a well-known character. Give every speaking character a voice of their own.
4. **Scale the cast to the film ({VIDEO_LENGTH} seconds).** Under 90 seconds: one hero, one villain, one anchor or teammate — three speaking characters at most. 90 to 240 seconds: the hero, the villain, one or two teammates and one anchor — four at most. Longer: a full team of up to five heroes, each with one power and one job. At most two powers per character.
5. **Map the beats onto the structure below.**
   - *Opening image & hook*: a cold open already in action — a rescue, a chase or a heist interrupted — with one quip. No origin story, no setup.
   - *Act I — the break*: the threat is bigger than the hero thought. The first clash ends with the hero losing — outclassed, humiliated — and the villain's plan gets a deadline.
   - *Act II — rising conflict*: the team assembles, or the plan is made, in between ordinary life; egos clash. A midpoint reversal — a betrayal, a teammate's secret, or the villain's argument — shakes the hero. Then the low point: the base falls, an ally is lost, the city is breached, and the hero wants to quit.
   - *Act III — the climax*: the rise. The anchor gives the hero a reason to stand; the suit comes back online; the rallying line is spoken. The comeback is won by a choice, a combo move, the flaw turned into a strength. A sacrifice is optional — leave it out of short films.
   - *Final image*: the city looks up; the last quip; then the stinger — the final beat hints that the universe is bigger (a second portal flickering, a signal from deep space, an unseen figure watching).
6. **Stage it for the camera.**
   - Conversations happen face to face: heroes unmask (visor up, mask off) to talk. With the mask on they only shout short lines.
   - Every power keeps one look and one sound, written the same words every time it appears.
   - No shapeshifting and no morphing effects: a suit is put on with plates snapping shut and lights powering on. A hero who transforms does so off screen — cut from the person to the already-changed hero.
   - One clear location per conversation. In every fight, say where the hero, the villain and the bystanders are.
   - Big effects have a cause and a consequence: a blast leaves a crater, a shockwave empties the street of glass.
7. **Fill the JSON the blockbuster way.** `title` is short and punchy — a hero name plus a stakes word, or a team name plus an event — and never the title of an existing film. `style` is the visual identity: "Live-action superhero blockbuster: photo-real visual effects, saturated primary-color hero suits with one glowing signature feature, a grounded modern city, teal-and-orange blockbuster grade, golden-hour hero shots and rim-lit silhouettes, IMAX-scale action, a witty and hopeful tone." For `characters`, `image_prompt` shows each hero unmasked — the face visible — in the complete suit, naming its primary and accent colors, its materials, its emblem and its one glowing feature; `voice_type` and `personality` say how the character jokes and what they are hiding.

## Precedence
The screenplay rules that follow (format, budgets, dialogue language) always hold. Where they leave the genre, tone, cast or beats open, the Marvel Action layers above decide.

{{include:_base/screenplay}}

## Input
{USER_INPUT}
