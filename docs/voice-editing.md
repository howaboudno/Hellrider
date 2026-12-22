# Hellrider — the voice editing manual

Everything here is doable from the PC or the phone, mid-session, while
talking. You cannot break anything: every built-in voice has **Reset to
default**, and if an experiment ever crashed the audio engine, your voice
falls back to dry automatically.

---

## 1. The one-minute version

1. Turn **PREVIEW** on (top bar) so you hear yourself in the headphones.
2. Tap the voice you want to tune, so it's live.
3. Tap the **chevron (⌄)** on that voice to open its editor.
4. Talk — keep talking — and drag one slider at a time. Changes apply
   **instantly to the live audio**; that's the whole tuning loop.
5. Happy? Press **Save**. Ruined it? **Reset to default**. Want both the old
   and the new? **Save as new**.

Tip: in Preview's `private` mode (Settings → Audio → Preview mode) the table hears
your *dry* voice while you audition — you can tune mid-session without
anyone hearing the experiments. In `live` mode they hear what you hear.

---

## 2. How the editor works

- **Chevron (⌄)** on any voice opens its parameter panel. Only one editor is
  open at a time.
- **Sliders apply live** — to the running audio, whether or not that voice is
  currently active. Nothing is written to disk while you drag.
- **Save** — keeps the current slider positions as that voice's new sound.
  The voice gets an **`edited`** chip so you can see it differs from factory.
- **Save as new** — creates a copy (a *custom* voice, in its own "Custom"
  group) with the current sliders; the original is untouched. Use this
  before big experiments, or to make variants (e.g. three different imps).
- **Reset to default** — built-in voices only; returns the *sound* to factory
  values. Your name and colour are kept — they aren't DSP settings.
- **Delete** — custom voices only, and it asks twice. Built-ins can't be deleted.
- Edits are **shared**: save on the PC and the phone sees it instantly, and
  vice versa. (Only the tap-vs-hold setting is per-device.)

### The live controls (added 16 Sep)

- **Intensity**, on the live voice's row: a slider from 0 % (you) to 150 %.
  It scales pitch and formant together, so "a bit less dragon" is one drag
  mid-scene without opening the editor. It's remembered per voice. Voices with
  no pitch stage (Radio, War Machine, Soul Coin) don't have one.
- **Crossfade** into and out of every voice. The default is 15 ms (Settings →
  Crossfades) — just enough to make a switch click-free. Each voice can carry
  its own time in its editor: give the werewolf 1200 ms and the change from
  human to beast *becomes* the performance. Both voices run during the fade,
  the outgoing one keeping its reverb tail.
- **MORPH** (top bar, or M): while it's lit, every switch uses the morph time
  (default 1000 ms) regardless of the voice's own setting. Turn it on for a
  transformation scene, off when the fight starts.
- **Discord hears** (top left) always says what is actually going out. In
  private preview it turns amber and says "No filter" while you audition.
- **Latency** (next to the meters) is the delay this app adds, mic to Discord.
  Settings → Audio → Latency has three profiles: Low latency (about 20–40 ms; takes the
  mic and the cable exclusively), Balanced, and Safe (troubleshooting only).
- **Scenes** (button in the soundboard header, or S; a third tab on the phone):
  one tap sets a voice *and* fires up to eight sounds. "Dragon lair" = Dragon
  voice + roar. Each scene has its own colour, icon and crossfade.
- **Keyboard**, on the PC: 1–9 for your favourite voices in order, Space for
  No filter, Esc for STOP ALL, P preview, M morph, S scenes.
- **Undo**: deleting a voice, clip or scene shows a toast with an Undo button
  for 45 seconds.

### Added 20 Sep

- **Hear it** — record a 3-second line of yourself once (Settings →
  Microphone → *Record a test line*). From then on the headphone button on
  any voice row, or *Hear it* in its editor, plays that line through the voice
  **in your headphones only** — Discord never hears an audition. Tune
  intensity or the editor, press *Hear it* again. Re-record any time.
- **Noise gate** (Settings → Mic): sits on the mic before the voice
  chain. *Learn room noise* listens for 3 s and sets the threshold above
  whatever it heard; the lamp next to the IN meter is green while the gate is
  open. Sounds and music are never gated. The GoXLR's own gate (GoXLR app →
  Mic → Gate) does the same job earlier in the chain — using both is fine.
- **Now playing** — a strip at the top of the soundboard lists every sound
  that is playing, with its own volume, a loop toggle, *Stop* (uses the clip's
  fade-out) and *Stop now*. Each clip's editor has **Loop** (ambience plays
  until stopped) and **Fade-out on stop** (0–5 s).
- **Play from here** — click anywhere on a clip's waveform to start it from
  that point; hovering shows the time.
- **Recent** — a row above the groups with the last four non-favourite voices
  you used, so an NPC who came back is one tap away. It never reorders under
  your finger: it only changes when a voice enters or leaves it.
- **Health** (top bar, wide screens): mic · cable · phones · drops. Green is
  good; amber means something is reconnecting or dropouts are arriving now;
  red means a device is gone. Tap it for Diagnostics. A lost device also
  raises a toast immediately, and another when it is back.
- **The active voice row "speaks"**: a thin white bar along its bottom follows
  your output level.
- **Session log** (Diagnostics → *This session*): every voice, sound and
  scene you fired, with the time. Also `logs\session.log`.
- **Themes** (Settings → Controls → This device only): Midnight (default), Avernus,
  Graphite. Per device, like text size.
- Subtle motion throughout (fades on activation, sheet and editor entrances);
  it respects the OS "reduce motion" setting.
- **Settings** is split into tabs: Audio, Mic, Music, Voices, Controls,
  System. The last tab you used is remembered per device.
- **v2.0 sections** across the top: Hellrider · Music · GoXLR · Mixer ·
  Session (see `docs/setup.md` §8d).
- **Music** (top of every tab): YouTube Music Desktop, controlled from
  here and sent to Discord ducked under your voice - through the mic feed
  or, for stereo at full bitrate, through a Discord bot. Setup in
  `docs/setup.md` §8b/§8c; "You hear" and Discord's level are independent.

### Naming and colouring

- Every panel opens with a **Name** field, a **Group** (type a new name to
  create one — "Chapter 3", "Elturel NPCs"), ten **colour swatches** and a
  grid of **icons** for the cap. All save the moment you change them. Rename
  anything — the Avernus names are suggestions; repurpose slots freely.
- **Order**: ▲ ▼ buttons at the bottom of every editor, or drag a row on the
  PC. Dropping a voice onto another voice also moves it into that group; a
  clip dropped onto another clip takes its category.
- **Group and category headings** rename too: hover the heading (it's always
  visible on the phone) and hit the pencil. Renaming a sound category moves
  every clip in it.
- Colour starts out functional — voices are the blue family (general fantasy
  azure, Avernus indigo), the soundboard is ember, preview and settings are
  violet, STOP ALL is crimson — and then it's yours.

Each row shows its colour in one of three ways. That's the whole visual
language of the list:

| The row looks like | It means |
|---|---|
| Dark slate, deep coloured cap | normal, at rest |
| Full colour, dark cap | a **favourite** — your standout voices |
| Full colour, **silver cap**, glowing | **live right now** |

So starring a voice is also how you make it vivid in the list.

---

## 3. How a voice is built

A voice is a **chain**: a list of effects the microphone signal flows
through, **top to bottom**, in the order shown in the editor. Each block in
the editor is one effect ("node"); order matters — distortion *before*
reverb sounds like a monster in a cave, distortion *after* reverb sounds like
a broken speaker playing a cave recording.

Two fixed rules:

- Each voice has at most **one Pitch / Formant** stage. It's the heart of
  almost every preset.
- Every chain ends in an invisible-ish **Limiter** that stops anything from
  clipping into Discord. Its ceiling is fixed; you can ignore it entirely.

You can't add or remove stages from the UI (that keeps the presets fast and
un-breakable) — but between the 22 chains there's a wide palette, and every
parameter of every stage is yours.

The set assumes **you do the acting**: age, accent, attitude and cadence are
yours. The chains add only what a throat can't — size, metal, space, the
supernatural. If you ever want a structurally different
chain ("goblin but with reverb"), ask Claude Code — it's a one-line change in
`data/presets_builtin.json`.

---

## 4. The effects, in plain language

### Pitch / Formant — *the* character knob

The most important stage, and the one worth actually understanding.

- **Pitch** (semitones, ± 24): how deep or high the voice is. −12 = one
  octave down, +12 = one octave up. Most usable characters live between −9
  and +10; beyond that intelligibility fades.
- **Formant** (semitones, ± 12): the **size of the creature** — technically
  the resonances of the throat and head, moved independently of pitch.
  Formant down = bigger skull, barrel chest. Formant up = smaller head,
  pinched throat. **This is the knob that makes "big" sound big.**
- **Mix**: blend of effected vs. your real voice. Keep at 1.00 for a clean
  transformation. Anything below ~0.9 adds your *real* voice underneath at
  its original pitch — two voices at once. That's wrong for subtlety but
  *great* for possession, demons, and "the god speaks through the priest".

The secret of convincing creatures — pitch and formant **doing different
amounts**:

| You want | Pitch | Formant |
|---|---|---|
| Huge creature, deep voice | −7 … −9 | −4 … −6 |
| Same note, bigger body (uncanny) | 0 | −4 … −8 |
| Small creature, sharp voice | +5 … +10 | +4 … +8 |
| Child (higher head, not chipmunk) | +4 … +6 | +6 … +8 |
| Subtle "not quite me" NPC | −2 … +2 | −2 … +2 |

If a shifted voice sounds "warbly" or smeared, reduce the **Pitch** amount —
don't lower Mix (that adds the second-voice effect instead).

### Detune layer — body and growl

Adds a quiet pitched *copy underneath* your voice (it doesn't replace it).
Usually tuned an octave down (−12) to add chest and menace.

- **Pitch**: interval of the layer. −12 = octave-down growl. +12 = angelic
  shimmer an octave up. Small offsets (±3–5) = thick, choir-ish unison.
- **Level**: how loud the layer is. −14 dB = felt, not heard. −6 dB =
  clearly a second voice.
- **Pre-delay**: pushes the layer a few ms behind you — more separation,
  more "presence in the room" and less "glued to my voice".

### Peak EQ — tone shaping

Boosts or cuts one region of the sound. Where **Frequency** points decides
what you're shaping:

| Frequency | What lives there |
|---|---|
| 80–200 Hz | chest, boom, rumble |
| 200–500 Hz | warmth — too much = mud |
| 800–2000 Hz | honk, nasality, "cheap radio" |
| 2000–4000 Hz | edge, aggression, intelligibility |
| 5000–8000 Hz | brightness, air, sibilance |

- **Gain**: + boosts, − cuts. ±3–6 dB is plenty; ±10+ is an effect.
- **Q**: how narrow the region is. 0.7 = broad and musical, 3+ = surgical.

### High-pass / Low-pass — remove lows / remove highs

- **High-pass** removes everything *below* its Frequency: raises thinness.
  180–300 Hz strips chest (radio, imp, ghost). Voices with no low end read
  as small, distant, or dead.
- **Low-pass** removes everything *above* its Frequency: raises muffle.
  6–9 kHz just softens; 3–4 kHz is "next room"; under 1 kHz is underwater.
- **Q** adds a slight emphasis right at the cutoff — leave near 0.7 unless
  you want a resonant "wah" edge.

### Band-pass — both at once

**Low cut** and **High cut** define the only band that survives. 400–3200 Hz
is the classic telephone/radio; the narrower the band, the cheaper the
speaker it sounds like.

### Noise gate — silence between phrases

Mutes the signal when you're quieter than **Threshold**. The GoXLR already
gates upstream, so the in-app gates exist for *character* (amnizu's clipped,
dead-air menace) more than for hygiene.

- **Threshold**: higher (toward −10) = cuts more aggressively, clipping
  word-tails. Lower = more natural.
- **Attack**: how fast it opens. Slow attack eats consonants.
- **Release**: how fast it closes. Short = abrupt, long = natural.

### Distortion — grit and rasp

- **Drive**: how hard the voice hits the distortion. More = more grit.
- **Shape**: `tanh` = warm, throaty growl · `hard` = harsh, blown-speaker
  fuzz · `fold` = nasty, splintered, otherworldly.
- **Tone**: dark ↔ bright grit.
- **Mix**: the big one. Distortion here is *parallel* — your clean voice
  stays and grit is blended in. 0.2–0.4 = texture; 0.6+ = the distortion IS
  the voice (war machine).

### Ring mod — metal and wrongness

Multiplies your voice with a pure tone; the result is inharmonic and
unsettling. **Frequency** low (30–100 Hz) = demonic flutter (devil, war
machine); mid (150–500 Hz) = bell-metal sheen (Zariel's 430 Hz halo);
high = full alien. **Mix** is potent — 0.05–0.15 is usually enough; 0.5 is
a Dalek.

### Bitcrush — digital decay

- **Bits**: fewer = fizzier, staticky (8 = grungy comms, 4 = barely holding
  together).
- **Downsample**: darker, aliased crunch — old sci-fi radio.
- **Mix**: blend; small amounts read as "transmission", large as "malfunction".

### Chorus — many of you

Slightly-detuned wobbling copies. **Rate** = wobble speed, **Depth** =
wobble width, **Voices** = thickness (1–4), **Mix** = amount. Slow + deep =
drunk/dreamlike/underwater; fast + shallow = shimmer (lulu). Depth beyond
~15 ms gets seasick — which is exactly right for `drowned`.

### Tremolo — volume waver

**Rate** = waver speed, **Depth** = how deep the dips go, **Shape**: sine =
ghostly breathing waver, square = mechanical chop. Ghost uses 4.5 Hz at 0.25
depth — enough to feel unstable without pulsing.

### Stutter — rhythmic chopping

Chops the voice on/off. **Rate** = chops per second, **Duty** = fraction
that's "on" (0.85 = tiny gaps — insectile tick; 0.5 = hard chop), **Mix**
below 1 keeps your continuous voice underneath the chop.

### Vocoder — the machine speaks

Your speech shapes a synthesizer tone: the classic robot.

- **Carrier**: the machine's larynx. `pulse`/`saw` = classic robot,
  `square` = hollower, `noise` = breath-machine whisper-bot.
- **Pitch**: the drone's note. The construct sits at 95 Hz; raise for a
  smaller machine.
- **Bands**: intelligibility. 20+ = clear; 8–12 = smeared and ancient.
- **Mix**: below 1 lets your real (pitched) voice back in for clarity —
  construct runs 0.8 so words survive.

### Whisperize — breath instead of voice

Removes the vocal-cord tone and keeps the breath and articulation.
**Amount** = fully voiced (0) → pure whisper (1). The middle is the creepy
zone: 0.5–0.7 is a voice *fraying into* whisper (ghost, soul coin). Whisper
carries little energy, which is why chains with it often end in a Gain stage.

### Reverb — the room

- **Size**: closet → cathedral.
- **Damping**: how fast highs die in the tail. High damping = soft, dark
  room; low = glassy, holy shimmer (celestial runs 0.2).
- **Pre-delay**: gap before the reverb starts. 20–30 ms keeps the voice
  crisp *in front of* a big space — that's Zariel's trick.
- **Mix**: how far away you are. 0.15 = presence, 0.3 = large room,
  0.5+ = the room is the point (sending, soul coin).

### Delay — echo

**Time** = gap between repeats, **Feedback** = how many repeats,
**Damping** = repeats get darker as they fade, **Mix** = echo loudness.
Sending uses a 140 ms slap with modest feedback — thought-in-your-head, not
canyon. Above ~400 ms it becomes an obvious "echo… echo…".

### Gain — plain volume

Some chains carry a Gain stage to compensate for level lost elsewhere
(swarm +10, ghost +4). If a voice is quieter or louder than your
other characters, this is the polite place to fix it — the limiter will
catch you if you overdo it.

### Limiter — the seatbelt

Always last, ceiling fixed at −1 dB. **Release** is the only knob; slower =
smoother recovery after loud moments. You will probably never touch it.

---

## 5. Recipes — "I want it to…"

| Wish | Do this |
|---|---|
| **Deeper / bigger** | Pitch −1 or −2 more; if it starts warbling, put Pitch back and take **Formant** down instead — formant does "bigger" more convincingly than pitch. |
| **Less extreme, keep the vibe** | Halve the *distance from zero* of Pitch and Formant (−8/−5 → −4 /−3). Don't touch Mix. |
| **More intelligible** | Reduce Distortion Mix and Ring mod Mix first (they eat consonants); raise a Peak EQ near 2500–3000 Hz by +2–3 dB; on the vocoder, raise Bands and Mix-in more dry. |
| **Scarier** | Detune layer Level up 2–3 dB (or Pitch it −12 if it isn't); a little Ring mod (40–60 Hz, Mix 0.08); Reverb Pre-delay 20 ms + Size up. |
| **Further away** | Reverb Mix up, Low-pass down toward 3–4 kHz, and reduce the voice's Gain a touch. |
| **Closer / more intimate** | Reverb Mix down, High-pass down (keep more chest), talk closer to the mic. |
| **Two-voices / possessed** | On Pitch / Formant, drop **Mix** to 0.5–0.7 — your true voice appears under the creature. |
| **Louder / quieter than my other voices** | Use the chain's Gain stage if it has one; otherwise the last EQ's Gain, gently. (Master levels for *everything* live in Settings → Audio → Levels.) |
| **Warblier = wrong** | Almost always: too much Pitch shift. Take Pitch toward 0 by 2, put the loss into Formant. |
| **Sounds like a kazoo / honks** | Find the Peak EQ boosting 800–2000 Hz and reduce its Gain, or widen its Q. |
| **Too muddy** | High-pass up toward 150–250 Hz, or cut (−2 to −4 dB) a Peak EQ around 300 Hz. |
| **Radio-ier** | Band-pass narrower (raise Low cut, lower High cut); a touch more Distortion Drive. |

---

## 6. Every preset, decoded

What each stage is *for*, and the knob you're most likely to want.
(Stages listed in signal order. Every chain ends in the Limiter, omitted here.)

### General fantasy

**Goblin** — nasty little humanoid.
Pitch +7 / Formant +5 shrinks you · Peak +4 dB @ 2.5 kHz adds sneer ·
Distortion (tanh, Mix 0.4) adds spit and rasp · High-pass 180 removes chest
so nothing about it sounds large. *Tune: Pitch ±2 sets how small; the Peak
gain is the sneer knob.*

**Ogre / Giant** — huge, thick, and *clean* (you supply the slow and the dumb).
Pitch −6 / **Formant −7** — size lives in the formant, so it's massive without
the demonic growl · Detune −12 st @ −20 dB, 3 ms — a sub-layer that fuses
into the voice instead of doubling it · Peak +4 dB @ 180 Hz adds boom ·
Low-pass 7.5 kHz keeps consonants. *Tune: Formant is the size knob; raise
Detune Level toward −14 only if you want it meaner.*

**Devil** — urbane infernal menace, up close.
Pitch −4 / Formant −3, still articulate · Detune −12 @ −10 dB, 4 ms — a
shadow fused under the words · Ring mod 52 Hz @ 0.12 — the infernal flutter ·
Distortion (fold, 0.3) splinters the edges · Reverb small and dark
(0.4, Mix 0.07) — presence, no echo. *Tune: Ring mod Mix is the "how
demonic" knob; 0.05 subtle, 0.2 overt.*

**Dragon** — huge and *intelligible at speaking pace*.
Pitch −7 / Formant −5 — deep, but words survive · Detune −12 @ −12 dB, 8 ms —
growl felt, not heard · Distortion (tanh, 0.28) smoke · Peak +5 dB @ 110 Hz,
chest of a building · **Peak +4 dB @ 2.8 kHz — the articulation lift** that
keeps consonants riding on top of all that mass · Reverb 0.6, Pre-delay
25 ms, Mix 0.14 — the cavern answers, briefly. *Tune: the 2.8 kHz Peak's
Gain is the clarity knob; Pitch to −8/−9 only for short roars.*

**Ghost** — unstable, faded, cold — in the room with you, not in a pipe.
Pitch −2, barely below life · Whisperize 0.45 frays the voice into breath ·
High-pass 320 removes the living body · Tremolo 4.5 Hz wavers it ·
Reverb 0.55, damped, Mix 0.18 — *near* you, which is scarier than echoing at
you · Gain +4 restores presence. *Tune: Whisperize Amount is the
death-slider — 0.3 recently dead, 0.8 long dead.*

**Construct / Golem** — the steam-golem robot (think Blitzcrank).
Pitch −4 / Formant −3 gives machine mass · Vocoder (saw @ 90 Hz, 24 bands,
Mix 0.55) — the synth larynx *under* your voice, words fully intact ·
Ring mod 115 Hz @ 0.12 — the metallic housing resonating · Band-pass
180–6800 — a speaker grille, not a broken mic. *Tune: Vocoder Mix is the
human↔robot slider (0.4 mostly you, 0.8 mostly machine); carrier Pitch up =
smaller machine.*

**Sending / Telepathy** — a voice *inside* the skull: close, soft, wrong.
Pitch +1 / Formant +1, uncanny-clean · Low-pass 5 kHz softens · Delay 120 ms,
Mix 0.15 — a faint mental after-image, not an echo · Reverb small and damped
(0.45, Mix 0.12) — intimate, no room to speak of. *Tune: it should feel
CLOSER than your normal voice; if it ever sounds like a space, take both
Mixes down.*

**Child** — you act the child; this shrinks the head.
Pitch +2 — just a nudge, so it doesn't sound like sped-up you · Formant +6 —
the physically-smaller-skull part you can't act · Peak +2 dB @ 3.2 kHz
brightens · High-pass 200 removes adult chest. *Tune: do your child voice
and adjust only Formant until it stops sounding like an adult doing one.*

**Crone** — you act the age; this adds the bone.
Pitch +1 / Formant +3 — a thin, pinched frame around *your* old-woman voice ·
Tremolo 6.5 Hz @ 0.10 — a faint unnatural shimmer under your own waver ·
Distortion (tanh, 0.15) — a little extra grit · Peak +3 dB @ 1.8 kHz adds
reed. *Tune: everything here is deliberately subtle — Formant is the one to
push if she should read less human.*

**Distant / Radio** — the other end of a bad link.
Band-pass 400–3200 (the speaker) · Distortion (hard, 0.5) overdrives it ·
Bitcrush 12-bit polish of static. *Tune: narrow the band-pass for worse
equipment.*

**Drowned / Underwater** — submerged.
Low-pass 900 Hz — water eats highs first · Chorus (3 voices, 14 ms deep) —
refraction wobble · Pitch −2 / Formant −1 — pressure. *Tune: Low-pass
Frequency = depth. 600 Hz is deep lake; 2 kHz is just rain.*

**Celestial** — your voice, radiant. (This is your own tuning, adopted as
the factory default.)
Pitch 0 — you speak; nothing shifts · Formant +2 — a slight lift out of the
mortal · Detune +1 st @ −12 dB, 22 ms — a shimmer-double that halos every
word · Reverb 0.6, Pre-delay 6 ms, Mix 0.5 — bathed in a medium bright hall ·
Peak +3 dB @ 6 kHz — the light itself. *Tune: Detune Level = how many
angels; Reverb Mix down if a scene needs it closer.*

**Swarm / Insects** — many small things pretending to be a voice.
Ring mod 180 Hz @ 0.5 — the buzz is half the signal · Stutter 28 Hz —
insect-wing chop · Band-pass 700–6500 — no body, all chitin · Pitch +4 /
Formant +3 · Gain +10 restores level after the band-pass. *Tune: Stutter
Rate = wing speed; Ring mod Mix = how inhuman.*

### Descent into Avernus

**Zariel** — an archangel wearing armor of command.
Pitch −2 / Formant −1 — authority, not monstrosity · Ring mod 430 Hz @ 0.07
— a faint *metallic sheen*, the sword in the voice · Peak +4 dB @ 2.2 kHz —
parade-ground cut · Reverb 0.7, Pre-delay 25 ms — a throne room that answers
her. *Tune: the Ring mod Mix between 0.04 (subtle) and 0.12 (fallen); more
Pre-delay = bigger hall.*

**Lulu** — small, bright, kind.
Pitch +6 / Formant +7 — hollyphant-sized · Chorus (5 ms, Mix 0.25) — a
gentle golden shimmer · Low-pass 9 kHz keeps softness · Reverb 0.3/0.12 —
close and warm. *Tune: Pitch down to +4 if she reads too "fairy".*

**Mad Maggie** — gravel and prophecy.
Pitch +2 / Formant +3 — wiry, not large · Distortion (fold, 0.35) — the
broken-glass rasp · Peak +5 dB @ 1.4 kHz — the cackle range · High-pass 200.
*Tune: Distortion Mix = madness; the Peak gain = shriek.*

**Imp / Quasit** — vicious small print.
Pitch +10 / Formant +8 — near the usable ceiling · Band-pass 500–7000 — tiny
body · Distortion (tanh, 0.3) — spite · Stutter 14 Hz, Duty 0.85 — a
flickering, twitchy edge. *Tune: Pitch to +8 if intelligibility suffers;
Stutter Mix to 0 for a calmer devil.*

**Bone Devil / Amnizu** — dry bureaucratic dread.
Pitch −6 / Formant −4 — large but exact · Noise gate −38 dB — words end
*dead*, no air between them · Peak +3 dB @ 2.8 kHz — clipped precision ·
Low-pass 7 kHz. Deliberately no reverb: hell's auditor stands close.
*Tune: the gate Threshold is the personality — harder = more dead-air
menace.*

**War Machine Comms** — shouted over an engine, through a failing radio.
Band-pass 350–2900 — the headset · Distortion (hard, 0.6) — overdriven ·
Ring mod 41 Hz @ 0.15 — engine coupling into the mic · Bitcrush 8-bit 3× —
the link is dying. *Tune: Bitcrush Mix = signal quality; band edges =
headset quality.*

**Soul Coin** — voices from inside the currency.
Whisperize 0.7 — mostly breath · Detune −5 @ −8 dB *and* +3 @ −10 dB — a
cluster of almost-voices around the words · Reverb 0.9/Mix 0.55 — sealed in
a small metal eternity · High-pass 300. *Tune: the two Detune Levels set how
many souls; Reverb Mix = how deep in the coin.*

**Hellrider** — resolve inside a helmet.
Pitch −3 / Formant −2 — a soldier, not a monster · Band-pass 280–5200 — the
helmet · Distortion (tanh, 0.35) — grit of the ride · Reverb 0.4/0.15 —
armor's small resonance. *Tune: widen the band-pass for less helmet.*

**Elturel Survivor** — almost you, and that's the point.
Pitch −1 · Peak +2 dB @ 300 Hz — a little weary warmth · Gain +2. The
smallest preset in the set: just enough separation from your own voice that
players *feel* the scene change. *Tune: this is the template for grounded
NPCs — Save as new, nudge Pitch ±1–2, rename.*

---

## 7. Safety rails

- **Reset to default** always returns a built-in to factory. Your customs
  are never touched by it.
- The **Limiter** means no slider combination can clip into Discord.
- If a chain ever errors, the engine drops you to **dry voice** and shows a
  red toast — audio never stops mid-session.
- All edits live in `data\presets_user.json`; delete that file (app closed)
  and everything returns to factory.
- Loud test: after big edits, say one line at *shout* volume while watching
  the OUT meter — if it slams the red constantly, take the chain's Gain (or
  last Peak) down a couple of dB.
