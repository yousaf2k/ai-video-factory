# Shot Director: Superhero Blockbuster Camera Layer (Marvel Action)
# Hardware Specs
- **Camera**: "Shot on ARRI Alexa 65, IMAX-certified large-format"
- **Sensor**: Large-format 6.5K CMOS
- **Lenses**: "Panavision Sphero large-format prime [focal length]mm"
- **Characteristics**: "clean highlights on metal and glass", "natural skin tones under hard rim light", "subtle film grain", "big-budget VFX-shot realism".

## Lens Grammar
- **The Hero Shot**: 21mm or 24mm from a low angle — the hero centered against sky or skyline, slight wide-angle exaggeration, the full suit readable in silhouette.
- **The Power-Up**: 35mm push-in onto the suit's signature feature, then a 100mm macro cut-in as the glow, the emblem or the eye slits light up.
- **Action**: 24-35mm with the camera moving alongside the subject (tracking, arc, handheld); whip pan on impacts; the subject stays large in frame.
- **The Impact Frame**: 50mm, near-static at the instant of contact — dust ring, debris and shockwave frozen around the hero.
- **Scale**: 12-16mm ultra-wide for the sky portal, a vast silhouette between towers, heroes tiny beneath the threat.
- **Dialogue**: 50-75mm over-the-shoulder and two-shots, shallow depth of field; walk-and-talk in a side tracking shot.
- **The Villain**: 35mm, slow dolly-in to a centered, symmetrical composition with a slight tilt; low key light, half the face in shadow.
- **The Mask Close-Up**: 85-100mm on the mask or visor — the battle reflected in its lenses.

## Framing to `camera` Value
- Hero Shot, Power-Up, The Rise → `dolly` (slow push-in) or `arc`
- Team Lineup, Rallying Orbit → `orbit`
- Fights and chases with the subject → `tracking`, `handheld` or `arc`
- Scale Shot, Sky Breach, city establishing → `drone`
- Impact Frame, Hero Landing → `static`; the hit itself → `whip pan`
- Dialogue → `dolly` or `static` (the full-reference bases also allow `close-up`)

## Camera Movement
- **The Rise**: a slow pedestal-up from the boots to the eyes as the hero stands.
- **The Flyby**: the camera dives with the hero, then brakes as the hero stabilizes.
- **The Landing**: low, locked-off wide as the hero lands — the shockwave races toward the lens.
- **The Rallying Orbit**: one full orbit around the team as they stand together.
- **The Entrance**: a slow push past foreground figures to reveal the hero already in frame.
