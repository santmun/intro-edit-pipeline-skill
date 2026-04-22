---
name: intro-edit-pipeline
description: Full automated intro video editing pipeline for Santiago Muñoz / Horizontes IA. Takes a raw .mp4, transcribes it, generates doodle-style B-roll via Kie AI, generates background music via Suno, builds a HyperFrames composition with word-by-word captions, kinetic typography, play card, social proof badges, B-roll with varied transitions, SFX, and renders with GPU. Use when Santi says "edita este video", "arma la intro de este video", "hazme la intro automatizada", or passes a .mp4 and wants the full editing pipeline.
---

# intro-edit-pipeline

End-to-end pipeline that takes a raw `.mp4` (horizontal 16:9 YouTube intro, typically 60-90s) and produces a fully edited video with: word-by-word captions, AI-generated doodle B-roll, kinetic typography, play card, social proof badges, background music, and SFX.

## When to use

Triggers:
- "edita este video"
- "hazme la intro automatizada de [path]"
- "arma la intro de este video"
- User passes a `.mp4` and wants full editing pipeline
- "genera el video con captions, broll y música"

For **vertical 9:16 shorts** → use `broll-for-video` instead.
For **SVG concept diagram intros** → use `santiago-intro` instead.
This skill is for **horizontal 1920×1080 YouTube long-form intros**.

## Architecture

```
video.mp4
   │
   ▼
[1] TRANSCRIBE — OpenAI Whisper API (word-level, es)
    → transcript.json
   │
   ▼
[2] PLAN B-ROLL — Analyze transcript, pick N images
    → broll-plan.json (prompts + target timestamps)
    Duration-based density:
      ≤60s   → 10 images
      60-90s → 14 images
      90-120s→ 18 images
      120-180s → 24 images
   │
   ▼
[3] GENERATE MUSIC — Suno API
    → music.mp3 (instrumental background, 0.18 volume)
    Detect vibe from transcript: energetic/calm/dramatic
   │
   ▼
[4] GENERATE B-ROLL — Kie AI Nano Banana 2
    → img-{slug}.jpg for each scene
    Style: hand-drawn whiteboard / stick-figure doodle
    Format: 16:9 (1920×1080)
   │
   ▼
[5] BUILD COMPOSITION — HyperFrames index.html
    - Video (muted) + audio (separate) — track 0/2
    - Background music — track 3, volume 0.18
    - B-roll images — tracks 1/4 alternating, varied transitions
    - Word-by-word captions (3 words/group, 74px Outfit 900)
    - Kinetic typography at impact moments
    - Play card (t=0.5 to ~6s)
    - Social proof badges (last 6s)
    - SFX on B-roll transitions
    - Fade to black at end
    - Watermark top-left
   │
   ▼
[6] LINT — npx hyperframes lint
   │
   ▼
[7] RENDER — npx hyperframes render --gpu --workers 8 --quality high
    → output.mp4
```

## Usage

```bash
# Full pipeline (auto mode)
/intro-edit-pipeline /path/to/video.mp4

# With custom output folder
/intro-edit-pipeline /path/to/video.mp4 --out /path/to/output/

# Skip music generation (reuse existing music.mp3 in bundle)
/intro-edit-pipeline /path/to/video.mp4 --skip-music

# Skip B-roll generation (reuse existing images)
/intro-edit-pipeline /path/to/video.mp4 --skip-broll

# Draft render (fast, lower quality)
/intro-edit-pipeline /path/to/video.mp4 --draft
```

## Workflow steps (what YOU do when invoked)

### Step 1 — Validate & create bundle

Check video exists, extract duration/dimensions via ffmpeg. Create bundle folder:

```
~/Documents/videosantiyoutube/intro-bundles/YYYY-MM-DD-{slug}/
```

Extract silent video + audio as separate files:
```bash
ffmpeg -y -i video.mp4 -an -c:v copy bundle/source-video.mp4
ffmpeg -y -i video.mp4 -ac 2 -ar 44100 -vn -c:a libmp3lame -b:a 192k bundle/source-audio.mp3
```

### Step 2 — Transcribe
```bash
python3 ~/.claude/skills/intro-edit-pipeline/scripts/transcribe.py <video_path> <bundle_path>
```
Reuses the same transcribe.py pattern from broll-for-video. Output: `bundle/transcript.json`.

### Step 3 — Plan B-roll
```bash
python3 ~/.claude/skills/intro-edit-pipeline/scripts/plan-broll.py <bundle_path>
```
Reads transcript, identifies N high-energy / visually representable moments, writes `bundle/broll-plan.json`.

### Step 4 — Generate music
```bash
python3 ~/.claude/skills/intro-edit-pipeline/scripts/generate-music.py <bundle_path>
```
Calls Suno API, downloads `bundle/music.mp3`. Detects vibe from transcript text (energetic → upbeat lo-fi, reflective → cinematic ambient, tutorial → neutral upbeat).

### Step 5 — Generate B-roll images
```bash
python3 ~/.claude/skills/intro-edit-pipeline/scripts/generate-broll.py <bundle_path>
```
Calls Kie AI Nano Banana 2 for each entry in `broll-plan.json`. Downloads `bundle/img-{slug}.jpg`.

### Step 6 — Build composition
```bash
python3 ~/.claude/skills/intro-edit-pipeline/scripts/build-composition.py <bundle_path>
```
Generates `bundle/hyperframes/index.html` — full HyperFrames composition.

### Step 7 — Lint + render
```bash
cd bundle/hyperframes
npx hyperframes lint
npx hyperframes render --gpu --workers 8 --quality high --output ../output.mp4
```

## API Keys

All in `~/.config/broll-for-video/keys.env` (same file used by broll-for-video):
```
OPENAI_API_KEY=...
KIE_AI_API_KEY=71f5d754a7581c618a48cb30d93ef4b0
SUNO_API_KEY=...
```

## Composition visual style (codified from demo-edit)

### Captions

- **Font**: Outfit 900 (falls back to Inter)
- **Size**: 74px
- **Color**: white (`#ffffff`), yellow (`#FACC15`) for emphasis words
- **Position**: absolute bottom 58px, centered
- **Groups**: 3 words per group max
- **Animation per word**: fade in + subtle scale-up (0.85→1.0), 100ms stagger
- **Yellow word trigger**: brand names (Claude, HeyGen, HyperFrames), action words ("gratis", "cero", "ya")

### B-roll images

- **Style prompt suffix**: always append to Kie AI prompts:
  `"hand-drawn whiteboard illustration, stick figures, doodle style, black lines on white background, simple and clean"`
- **Transition variety** — rotate through these patterns:
  1. `pan-right` — x: -25px enter → +10px drift, crossfade opacity
  2. `wipe-from-right` — x: +60px enter → drift left
  3. `scale-pop` — scale 1.12 → 1.03 on enter, back.out ease
  4. `pan-up` — y: +30px enter → drift up
  5. `wipe-from-left` — x: -60px enter → drift right
  6. `zoom-bounce` — scale 0.92 → 1.02 on enter, back.out(1.5)
- **Tracks**: alternate tracks 1 and 4 (never both active simultaneously)
- **Duration**: 2.5–4.5s per clip
- **Gap**: minimum 0.15s between clips on same track
- **All images**: `object-fit: cover`, `position: absolute; inset: 0`, z-index 5

### Kinetic typography

Auto-detect impact moments from transcript:
- Negation words: "sin", "nunca", "imposible", "no" → `kt-hero` 168px uppercase
- Numbers + unit: "$X", "X%" → `kt-hero` + `kt-cyan`
- Strong claims: "cambió", "reconsideré", "funciona" → italic `kt-hero`

KT block:
- `kt-sub` (104px, weight 900, white 82%) for supporting line
- `kt-hero` (168px, weight 900, white) for main punch word
- `kt-cyan` class: color `#22D3EE`
- Duration: 1.5–2.5s per block
- Entrance: y+40 → y0 with power3.out

### Play card

Appears first 0.5–6s:
- Right side: `right: 130px`, vertically centered
- Rounded dark circle (220px) with cyan glow + play triangle
- Ring animation: rotate-pulse on `#play-ring`

### Watermark

Top-left, 0 → full video:
- Text: `@horizontesIA` or channel name from brand.json
- Font: Outfit 700, 20px, white 92%
- Background: `rgba(0,0,0,0.50)`, cyan border `rgba(34,211,238,0.40)`

### Social proof badges

Last 6s of video:
- Frosted glass overlay (`backdrop-filter: blur(20px)`)
- 3 badges: Age / years with AI / community size
- Values from `brand.json`
- Entrance: stagger 0.18s, scale 0.88 → 1.0

### SFX

SFX files must exist in `bundle/hyperframes/`:
- `sfx-whoosh.wav` — on wipe/pan B-roll transitions
- `sfx-click.wav` — on first B-roll or kinetic moments
- `sfx-pop.wav` — on question moments in transcript
- `sfx-bell.wav` — on brand name mentions (HeyGen, Claude Code, HyperFrames)
- `sfx-tick.wav` — on numbered lists / countdown moments

Copy SFX from demo-edit if not present:
```bash
cp /Users/santiagomunoz/Documents/videosantiyoutube/demo-edit/sfx-*.wav bundle/hyperframes/
```

### Music

- Volume: 0.18 (never higher — voice must be dominant)
- Track index: 3

### Fade to black

Last 1.0s of video: `tl.to('#fade-black', {opacity:1, duration:1.0}, duration-1.0)`

## Brand kit (brand.json defaults)

```json
{
  "channel": "@horizontesIA",
  "name": "Santiago Muñoz",
  "age": 21,
  "years_ai": 3,
  "community": "600+",
  "community_label": "miembros",
  "accent_cyan": "#22D3EE",
  "accent_yellow": "#FACC15"
}
```

## Kinetic moment auto-detection rules

Scan transcript for these patterns (case-insensitive, Spanish):

| Pattern | KT type | Example |
|---------|---------|---------|
| `sin \w+` | hero + sub "Sin X" | "sin abrir CapCut" |
| `\$\d+` / `\d+ dólares` / `gratis` | price-hero | "$5 dólares" |
| `reconsider[eé]` / `cambió` / `funciona` | italic hero | "ya lo reconsideré" |
| `primer` / `segundo` / `tercero` | number-hero | "el primer paso" |
| `imposible` / `nunca` / `sin duda` | shock-hero | "imposible sin IA" |

## B-roll prompt formula

```
"[3-word slug from transcript translated to English concept], 
hand-drawn whiteboard illustration, stick figure doodle, 
black lines on white background, simple clean style, 
no color fills, marker sketch"
```

Examples:
- Transcript: "sin abrir CapCut" → prompt: "video editing without software, hand-drawn whiteboard..."
- Transcript: "editorial con IA" → prompt: "AI editor robot at computer, hand-drawn whiteboard..."
- Transcript: "600 miembros comunidad" → prompt: "community of people online, hand-drawn whiteboard..."

## File structure

```
intro-bundles/2026-04-22-demo-edit/
├── source-video.mp4          ← silent (audio stripped)
├── source-audio.mp3          ← extracted audio
├── transcript.json           ← Whisper word-level output
├── broll-plan.json           ← planned images with prompts + timestamps
├── music.mp3                 ← Suno generated background music
├── img-{slug}.jpg            ← Kie AI generated images
└── hyperframes/
    ├── index.html            ← HyperFrames composition
    ├── hyperframes.json
    ├── source-video.mp4      ← symlinked or copied
    ├── source-audio.mp3
    ├── music.mp3
    ├── img-*.jpg
    ├── sfx-*.wav
    ├── {logo}.png            ← brand logo if applicable
    └── output.mp4            ← final render
```

## Scripts

```
~/.claude/skills/intro-edit-pipeline/scripts/
  transcribe.py        ← Whisper API transcription (mirrors broll-for-video)
  plan-broll.py        ← transcript → broll-plan.json
  generate-broll.py    ← Kie AI image generation from broll-plan.json
  generate-music.py    ← Suno API music generation
  build-composition.py ← transcript + broll-plan + images → index.html
```

## Critical rules (never break these)

1. **Audio architecture**: video element always muted + separate `<audio>` for voice. Music on track 3.
2. **Track alternation**: B-roll alternates track 1 / track 4. Never two clips active on the same track simultaneously.
3. **No exit animations**: B-roll uses `gsap.from()` for entrance only. Opacity fade-out is the exit (0.3s before next clip on same track starts).
4. **Caption groups max 3 words**: longer groups cause text overflow. Enforce hard limit.
5. **KT blocks z-index > captions**: KT at z-index 11, captions at 11 too but KT blocks hide captions by overlapping.
6. **SFX volume**: always ≤0.65. Never exceed voice track level.
7. **Always lint before render**: `npx hyperframes lint` must pass with 0 errors.
8. **GPU render**: always `--gpu --workers 8`. Never render without GPU flags on Apple Silicon.
9. **Never use repeat: -1**: calculate exact repeat count for any looping animations.
10. **Brand logo opacity**: fade in at t=0 with opacity 0→1 over 0.4s. Keep visible until first B-roll.
