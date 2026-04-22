#!/usr/bin/env python3
"""
build-composition.py — Build a HyperFrames index.html from transcript + B-roll plan.

Usage: python3 build-composition.py <bundle_path> [--logo <path>] [--channel @handle]

Reads:
  <bundle_path>/transcript.json
  <bundle_path>/broll-plan.json
  <bundle_path>/music.mp3
  <bundle_path>/source-video.mp4
  <bundle_path>/source-audio.mp3
  <bundle_path>/img-*.jpg  (generated B-roll images)

Writes:
  <bundle_path>/hyperframes/index.html

Composition structure:
  - 1920×1080 horizontal video
  - Track 0: source-video.mp4 (muted)
  - Track 2: source-audio.mp3
  - Track 3: music.mp3 (volume 0.18)
  - Track 4+: SFX
  - Track 1/alt: B-roll images (alternating tracks 1 and 4)
  - Track 5: logo/watermark (t=0 to end)
  - Track 14: play card (t=0.5 to ~6s)
  - Track 15: social proof badges (last 6s)
  - Track 20+: kinetic typography blocks
  - Caption bar + caption groups (z-index 10/11)
"""

import sys
import json
import re
import shutil
from pathlib import Path
from datetime import datetime


# ── Brand defaults ──────────────────────────────────────────────────────────

BRAND = {
    "channel": "@horizontesIA",
    "name": "Santiago Muñoz",
    "age": 21,
    "years_ai": 3,
    "community": "600+",
    "community_label": "miembros",
    "accent_cyan": "#22D3EE",
    "accent_yellow": "#FACC15",
}

# ── Transition presets (rotate through these) ───────────────────────────────

TRANSITIONS = [
    "pan-right",
    "wipe-from-right",
    "scale-pop",
    "pan-up",
    "wipe-from-left",
    "zoom-bounce",
    "crossfade",
]

# ── KT (kinetic typography) trigger patterns ────────────────────────────────

KT_PATTERNS = [
    (r"\bsin\s+\w+", "negation"),
    (r"\b(gratis|gratuito|gratuita)\b", "impact"),
    (r"\b(reconsider[eé]|cambió|cambio|funciona)\b", "pivot"),
    (r"\b(increíble|increible|alucinante|brutal)\b", "impact"),
    (r"\b\$\d+[\s]*(dólares|pesos|usd|USD)?\b", "price"),
    (r"\b(imposible|nunca|jamás)\b", "shock"),
]

# Yellow-highlight words in captions
YELLOW_WORDS = {
    "claude", "code", "heygen", "hyperframes", "capcut", "suno",
    "openai", "chatgpt", "gratis", "cero", "ai", "ia",
    "inteligencia", "artificial", "gratuito", "gratuita",
}

# ── Helpers ──────────────────────────────────────────────────────────────────

def load_json(path: Path) -> dict | list:
    return json.loads(path.read_text())


def get_words(transcript: dict) -> list:
    words = transcript.get("words", [])
    if not words:
        for seg in transcript.get("segments", []):
            for w in seg.get("words", []):
                words.append({"word": w.get("word", ""), "start": w.get("start", 0), "end": w.get("end", 0)})
    return words


def clean_word(w: str) -> str:
    return re.sub(r"[^\w]", "", w).strip()


def is_yellow(w: str) -> bool:
    return clean_word(w).lower() in YELLOW_WORDS


def group_words(words: list, max_per_group: int = 3) -> list[dict]:
    """Group transcript words into caption groups of up to 3 words."""
    groups = []
    i = 0
    while i < len(words):
        chunk = words[i:i + max_per_group]
        groups.append({
            "words": chunk,
            "start": chunk[0]["start"],
            "end": chunk[-1]["end"],
        })
        i += max_per_group
    return groups


def detect_kt_moments(words: list) -> list[dict]:
    """Detect kinetic typography moments from transcript."""
    full_text = " ".join(w.get("word", w.get("text", "")) for w in words)
    moments = []
    for pattern, kt_type in KT_PATTERNS:
        for m in re.finditer(pattern, full_text, re.IGNORECASE):
            # Find the word index closest to this match
            char_offset = m.start()
            running = 0
            for i, w in enumerate(words):
                word_len = len(w.get("word", w.get("text", ""))) + 1
                if running + word_len > char_offset:
                    t_start = w["start"]
                    # Grab up to 4 words for context
                    chunk = words[i:i+4]
                    chunk_text = " ".join(w.get("word", w.get("text", "")).strip() for w in chunk)
                    moments.append({
                        "start": t_start,
                        "end": chunk[-1]["end"] if chunk else t_start + 2.0,
                        "text": chunk_text,
                        "type": kt_type,
                    })
                    break
                running += word_len

    # Deduplicate by proximity (merge moments within 1s of each other)
    moments.sort(key=lambda m: m["start"])
    deduped = []
    for m in moments:
        if deduped and m["start"] - deduped[-1]["start"] < 1.0:
            continue
        deduped.append(m)
    return deduped[:8]  # cap at 8 KT moments


def kt_lines(text: str) -> tuple[str, str]:
    """Split text into (sub-line, hero-line) for KT display."""
    words = text.strip().split()
    if len(words) <= 2:
        return ("", words[0] if words else "")
    # hero = last word (often the punch word), sub = preceding words
    hero = words[-1].upper()
    sub = " ".join(words[:-1])
    # Trim sub to max 3 words
    sub_words = sub.split()[-3:]
    return (" ".join(sub_words), hero)


def transition_tweens(br_id: str, t_start: float, duration: float, transition: str) -> list[str]:
    """Generate GSAP tweens for a B-roll clip."""
    tweens = []
    t_exit = round(t_start + duration - 0.3, 3)

    if transition == "pan-right":
        tweens += [
            f"tl.set('#{br_id}',{{x:-25,scale:1.04,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,duration:0.4,ease:'power2.out'}},{t_start});",
            f"tl.to('#{br_id}',{{x:10,duration:{duration},ease:'none'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.3,ease:'power2.in'}},{t_exit});",
        ]
    elif transition == "wipe-from-right":
        tweens += [
            f"tl.set('#{br_id}',{{x:60,scale:1.03,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,x:0,duration:0.5,ease:'expo.out'}},{t_start});",
            f"tl.to('#{br_id}',{{x:-20,duration:{duration},ease:'none'}},{round(t_start+0.5,3)});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.3,ease:'power2.in'}},{t_exit});",
        ]
    elif transition == "scale-pop":
        tweens += [
            f"tl.set('#{br_id}',{{scale:1.12,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,scale:1.03,duration:0.45,ease:'back.out(1.2)'}},{t_start});",
            f"tl.to('#{br_id}',{{scale:1.0,duration:{duration},ease:'none'}},{round(t_start+0.45,3)});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.3,ease:'power2.in'}},{t_exit});",
        ]
    elif transition == "pan-up":
        tweens += [
            f"tl.set('#{br_id}',{{y:30,scale:1.04,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,y:0,duration:0.5,ease:'power3.out'}},{t_start});",
            f"tl.to('#{br_id}',{{y:-22,duration:{duration},ease:'none'}},{round(t_start+0.5,3)});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.3,ease:'power2.in'}},{t_exit});",
        ]
    elif transition == "wipe-from-left":
        tweens += [
            f"tl.set('#{br_id}',{{x:-60,scale:1.03,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,x:0,duration:0.5,ease:'expo.out'}},{t_start});",
            f"tl.to('#{br_id}',{{x:18,duration:{duration},ease:'none'}},{round(t_start+0.5,3)});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.3,ease:'power2.in'}},{t_exit});",
        ]
    elif transition == "zoom-bounce":
        tweens += [
            f"tl.set('#{br_id}',{{scale:0.92,transformOrigin:'center center'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:1,scale:1.02,duration:0.5,ease:'back.out(1.5)'}},{t_start});",
            f"tl.to('#{br_id}',{{scale:1.06,duration:{duration},ease:'none'}},{round(t_start+0.5,3)});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.35,ease:'power2.in'}},{t_exit});",
        ]
    else:  # crossfade
        tweens += [
            f"tl.to('#{br_id}',{{opacity:1,duration:0.5,ease:'power2.inOut'}},{t_start});",
            f"tl.to('#{br_id}',{{opacity:0,duration:0.5,ease:'power2.inOut'}},{t_exit});",
        ]
    return tweens


# ── HTML generation ──────────────────────────────────────────────────────────

def build_html(
    duration: float,
    words: list,
    caption_groups: list,
    broll_plan: list,
    kt_moments: list,
    has_logo: bool,
    logo_filename: str,
    channel: str,
    brand: dict,
) -> str:
    lines = []

    # ── DOCTYPE + head ──────────────────────────────────────────────────────
    lines.append('<!doctype html>')
    lines.append('<html lang="es">')
    lines.append('  <head>')
    lines.append('    <meta charset="UTF-8" />')
    lines.append('    <meta name="viewport" content="width=1920, height=1080" />')
    lines.append('    <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>')
    lines.append('    <style>')
    lines.append('      * { margin:0; padding:0; box-sizing:border-box; }')
    lines.append('      html, body { margin:0; width:1920px; height:1080px; overflow:hidden; background:#000; }')
    lines.append('')
    lines.append('      #caption-bar {')
    lines.append('        position:absolute; bottom:0; left:0;')
    lines.append('        width:100%; height:280px;')
    lines.append('        background: linear-gradient(to top, rgba(0,0,0,0.88) 0%, rgba(0,0,0,0.42) 50%, transparent 100%);')
    lines.append('        pointer-events:none; z-index:10;')
    lines.append('      }')
    lines.append('')
    lines.append('      #captions-wrap { position:absolute; inset:0; z-index:11; pointer-events:none; }')
    lines.append('      .cgroup {')
    lines.append('        position:absolute; bottom:58px; left:0; width:100%;')
    lines.append('        text-align:center;')
    lines.append("        font-family:'Outfit','Inter',sans-serif;")
    lines.append('        font-size:74px; font-weight:900; letter-spacing:0; line-height:1;')
    lines.append('        opacity:0; visibility:hidden;')
    lines.append('        white-space:nowrap;')
    lines.append('      }')
    lines.append('      .cword {')
    lines.append('        display:inline-block;')
    lines.append('        color:#ffffff;')
    lines.append('        margin-right:14px;')
    lines.append('        transform-origin:center bottom;')
    lines.append('        will-change:transform,color;')
    lines.append('      }')
    lines.append('      .cword:last-child { margin-right:0; }')
    lines.append('      .cword.yellow { color:#FACC15; }')
    lines.append('')
    lines.append('      #watermark {')
    lines.append('        position:absolute; top:36px; left:44px;')
    lines.append("        font-family:'Outfit','Inter',sans-serif;")
    lines.append('        font-size:20px; font-weight:700;')
    lines.append('        color:rgba(255,255,255,0.92); letter-spacing:0.3px;')
    lines.append('        background:rgba(0,0,0,0.50);')
    lines.append('        padding:9px 20px; border-radius:8px;')
    lines.append('        border:1px solid rgba(34,211,238,0.40);')
    lines.append('        opacity:0; z-index:20;')
    lines.append('      }')
    lines.append('')
    lines.append('      .broll {')
    lines.append('        position:absolute; inset:0;')
    lines.append('        width:100%; height:100%; object-fit:cover;')
    lines.append('        opacity:0; z-index:5; pointer-events:none;')
    lines.append('        transform-origin:center center;')
    lines.append('      }')
    lines.append('')
    if has_logo:
        lines.append('      #cc-logo {')
        lines.append('        position:absolute; left:60px; top:340px;')
        lines.append('        width:580px; border-radius:16px;')
        lines.append('        opacity:0; z-index:8; pointer-events:none;')
        lines.append('        box-shadow:0 20px 70px rgba(0,0,0,0.7), 0 0 0 2px rgba(34,211,238,0.18), 0 0 60px rgba(34,211,238,0.12);')
        lines.append('      }')
        lines.append('')
    lines.append('      #fade-black {')
    lines.append('        position:absolute; inset:0;')
    lines.append('        background:#000; opacity:0;')
    lines.append('        z-index:30; pointer-events:none;')
    lines.append('      }')
    lines.append('')
    lines.append('      #play-card {')
    lines.append('        position:absolute; right:130px; top:50%; margin-top:-110px;')
    lines.append('        display:flex; align-items:center; justify-content:center;')
    lines.append('        z-index:7; pointer-events:none; opacity:0;')
    lines.append('      }')
    lines.append('      #play-circle {')
    lines.append('        width:220px; height:220px; border-radius:36px;')
    lines.append('        background:rgba(0,0,0,0.78);')
    lines.append('        border:3px solid rgba(255,255,255,0.88);')
    lines.append('        display:flex; align-items:center; justify-content:center;')
    lines.append('        position:relative;')
    lines.append('        box-shadow:0 0 55px rgba(34,211,238,0.4), 0 0 110px rgba(34,211,238,0.18), 0 20px 60px rgba(0,0,0,0.6);')
    lines.append('      }')
    lines.append('      #play-ring {')
    lines.append('        position:absolute; inset:-14px; border-radius:48px;')
    lines.append('        border:2px solid rgba(34,211,238,0.65);')
    lines.append('        transform-origin:center center;')
    lines.append('      }')
    lines.append('      #play-triangle {')
    lines.append('        width:0; height:0;')
    lines.append('        border-top:40px solid transparent;')
    lines.append('        border-bottom:40px solid transparent;')
    lines.append('        border-left:68px solid #ffffff;')
    lines.append('        margin-left:16px;')
    lines.append('        filter:drop-shadow(0 0 12px rgba(255,255,255,0.6));')
    lines.append('      }')
    lines.append('')
    lines.append('      #badges-wrap { position:absolute; inset:0; z-index:9; pointer-events:none; }')
    lines.append('      #badges-frosted {')
    lines.append('        position:absolute; inset:0;')
    lines.append('        background:rgba(4,6,18,0.72);')
    lines.append('        backdrop-filter:blur(20px) saturate(1.3);')
    lines.append('        -webkit-backdrop-filter:blur(20px) saturate(1.3);')
    lines.append('        opacity:0;')
    lines.append('      }')
    lines.append('      #badges-content {')
    lines.append('        position:relative; z-index:1;')
    lines.append('        display:flex; justify-content:center; align-items:center;')
    lines.append('        gap:40px; height:100%; padding:0 100px;')
    lines.append('      }')
    lines.append('      .badge-item {')
    lines.append('        display:flex; flex-direction:column; align-items:center; justify-content:center;')
    lines.append('        background:rgba(255,255,255,0.07);')
    lines.append('        border:1px solid rgba(255,255,255,0.14);')
    lines.append('        border-top:1px solid rgba(255,255,255,0.26);')
    lines.append('        border-radius:22px; padding:34px 56px 28px;')
    lines.append('        min-width:300px; text-align:center; opacity:0;')
    lines.append('        box-shadow:0 10px 48px rgba(0,0,0,0.55), inset 0 1px 0 rgba(255,255,255,0.09);')
    lines.append('      }')
    lines.append('      .badge-label {')
    lines.append("        font-family:'Outfit','Inter',sans-serif;")
    lines.append('        font-size:15px; font-weight:600; letter-spacing:1.2px; text-transform:uppercase;')
    lines.append('        color:rgba(255,255,255,0.50); margin-bottom:6px;')
    lines.append('      }')
    lines.append('      .badge-value {')
    lines.append("        font-family:'Playfair Display','Georgia',serif;")
    lines.append('        font-style:italic; font-weight:700;')
    lines.append('        font-size:80px; line-height:1; letter-spacing:-2px;')
    lines.append('        color:#22D3EE;')
    lines.append('      }')
    lines.append('      .badge-unit {')
    lines.append("        font-family:'Playfair Display','Georgia',serif;")
    lines.append('        font-style:italic; font-weight:400;')
    lines.append('        font-size:20px; color:rgba(255,255,255,0.75); margin-top:6px;')
    lines.append('      }')
    lines.append('')
    lines.append('      .kt-block {')
    lines.append('        position:absolute; inset:0;')
    lines.append('        display:flex; flex-direction:column;')
    lines.append('        justify-content:center; align-items:center; gap:8px;')
    lines.append('        pointer-events:none; z-index:11;')
    lines.append('      }')
    lines.append('      .kt-hero {')
    lines.append("        font-family:'Outfit','Inter',sans-serif;")
    lines.append('        font-weight:900; text-transform:uppercase; text-align:center;')
    lines.append('        font-size:168px; letter-spacing:-5px; line-height:0.88;')
    lines.append('        color:#ffffff;')
    lines.append('        -webkit-text-stroke:4px rgba(0,0,0,0.95);')
    lines.append('        paint-order:stroke fill;')
    lines.append('        text-shadow:0 8px 60px rgba(0,0,0,0.9);')
    lines.append('        opacity:0; will-change:transform,opacity;')
    lines.append('      }')
    lines.append('      .kt-sub {')
    lines.append("        font-family:'Outfit','Inter',sans-serif;")
    lines.append('        font-weight:900; text-transform:uppercase; text-align:center;')
    lines.append('        font-size:104px; letter-spacing:-2px; line-height:0.92;')
    lines.append('        color:rgba(255,255,255,0.82);')
    lines.append('        -webkit-text-stroke:3px rgba(0,0,0,0.90);')
    lines.append('        paint-order:stroke fill;')
    lines.append('        text-shadow:0 6px 40px rgba(0,0,0,0.85);')
    lines.append('        opacity:0; will-change:transform,opacity;')
    lines.append('      }')
    lines.append('      .kt-cyan { color:#22D3EE; }')
    lines.append('      .kt-italic { font-style:italic; }')
    lines.append('    </style>')
    lines.append('  </head>')
    lines.append('  <body>')

    # ── Root composition div ─────────────────────────────────────────────────
    dur_str = str(round(duration, 2))
    lines.append(f'    <div id="root" data-composition-id="main" data-start="0"')
    lines.append(f'         data-duration="{dur_str}" data-width="1920" data-height="1080">')
    lines.append('')

    # ── Video + audio ────────────────────────────────────────────────────────
    lines.append(f'      <video id="a-roll" class="clip" src="source-video.mp4"')
    lines.append(f'             data-start="0" data-duration="{dur_str}" data-track-index="0"')
    lines.append(f'             muted playsinline')
    lines.append(f'             style="position:absolute;inset:0;width:100%;height:100%;object-fit:cover;">')
    lines.append(f'      </video>')
    lines.append('')
    lines.append(f'      <audio id="voice" src="source-audio.mp3"')
    lines.append(f'             data-start="0" data-duration="{dur_str}"')
    lines.append(f'             data-track-index="2" data-volume="1">')
    lines.append(f'      </audio>')
    lines.append('')
    lines.append(f'      <audio id="bg-music" src="music.mp3"')
    lines.append(f'             data-start="0" data-duration="{dur_str}"')
    lines.append(f'             data-track-index="3" data-volume="0.18">')
    lines.append(f'      </audio>')
    lines.append('')

    # ── SFX ──────────────────────────────────────────────────────────────────
    # Place SFX at the start of the first few B-roll clips
    sfx_track = 6
    sfx_entries = []
    if broll_plan:
        sfx_entries.append((broll_plan[0]["timestamp_start"], "sfx-whoosh.wav", 0.26, 0.55))
    if len(broll_plan) > 1:
        sfx_entries.append((broll_plan[1]["timestamp_start"], "sfx-click.wav", 0.21, 0.65))
    if len(broll_plan) > 3:
        sfx_entries.append((broll_plan[3]["timestamp_start"], "sfx-bell.wav", 0.71, 0.60))
    # SFX at badges time
    badges_start = round(duration - 6.0, 2)
    sfx_entries.append((badges_start, "sfx-whoosh.wav", 0.26, 0.40))
    sfx_entries.append((badges_start + 0.3, "sfx-bell.wav", 0.71, 0.55))
    sfx_entries.append((badges_start + 0.48, "sfx-bell.wav", 0.71, 0.50))
    sfx_entries.append((badges_start + 0.66, "sfx-bell.wav", 0.71, 0.45))

    for t, src, dur_sfx, vol in sfx_entries:
        lines.append(f'      <audio class="clip" src="{src}"')
        lines.append(f'             data-start="{round(t,2)}" data-duration="{dur_sfx}"')
        lines.append(f'             data-track-index="{sfx_track}" data-volume="{vol}">')
        lines.append(f'      </audio>')
        sfx_track += 1
    lines.append('')

    # ── Logo ─────────────────────────────────────────────────────────────────
    if has_logo:
        first_broll_start = broll_plan[0]["timestamp_start"] if broll_plan else 6.5
        logo_duration = round(first_broll_start + 0.2, 2)
        lines.append(f'      <img id="cc-logo" class="clip" src="{logo_filename}"')
        lines.append(f'           data-start="0" data-duration="{logo_duration}" data-track-index="5" alt="Logo">')
        lines.append('')

    # ── B-roll clips ──────────────────────────────────────────────────────────
    for i, entry in enumerate(broll_plan):
        br_id = f"br-{i}"
        track = 1 if i % 2 == 0 else 4
        t_start = entry["timestamp_start"]
        t_dur = entry["duration"]
        src = entry["filename"]
        lines.append(f'      <img id="{br_id}" class="clip broll" src="{src}"')
        lines.append(f'           data-start="{t_start}" data-duration="{round(t_dur,2)}" data-track-index="{track}" alt="">')
    lines.append('')

    # ── Play card ─────────────────────────────────────────────────────────────
    play_end = min(6.5, broll_plan[0]["timestamp_start"] - 0.2) if broll_plan else 6.0
    lines.append(f'      <div id="play-card" class="clip"')
    lines.append(f'           data-start="0.5" data-duration="{round(play_end - 0.5, 2)}" data-track-index="14">')
    lines.append(f'        <div id="play-circle">')
    lines.append(f'          <div id="play-ring"></div>')
    lines.append(f'          <div id="play-triangle"></div>')
    lines.append(f'        </div>')
    lines.append(f'      </div>')
    lines.append('')

    # ── Social proof badges ───────────────────────────────────────────────────
    badges_dur = round(duration - badges_start, 2)
    lines.append(f'      <div id="badges-wrap" class="clip"')
    lines.append(f'           data-start="{badges_start}" data-duration="{badges_dur}" data-track-index="15">')
    lines.append(f'        <div id="badges-frosted"></div>')
    lines.append(f'        <div id="badges-content">')
    lines.append(f'          <div class="badge-item" id="badge-0">')
    lines.append(f'            <span class="badge-label">📅 Edad</span>')
    lines.append(f'            <span class="badge-value">{brand["age"]}</span>')
    lines.append(f'            <span class="badge-unit">años</span>')
    lines.append(f'          </div>')
    lines.append(f'          <div class="badge-item" id="badge-1">')
    lines.append(f'            <span class="badge-label">🤖 Con IA</span>')
    lines.append(f'            <span class="badge-value">{brand["years_ai"]}</span>')
    lines.append(f'            <span class="badge-unit">años</span>')
    lines.append(f'          </div>')
    lines.append(f'          <div class="badge-item" id="badge-2">')
    lines.append(f'            <span class="badge-label">👥 Comunidad</span>')
    lines.append(f'            <span class="badge-value">{brand["community"]}</span>')
    lines.append(f'            <span class="badge-unit">{brand["community_label"]}</span>')
    lines.append(f'          </div>')
    lines.append(f'        </div>')
    lines.append(f'      </div>')
    lines.append('')

    # ── Kinetic typography blocks ─────────────────────────────────────────────
    kt_track = 20
    for ki, kt in enumerate(kt_moments):
        kt_id = f"kt-{ki + 1}"
        sub_text, hero_text = kt_lines(kt["text"])
        kt_dur = min(round(kt["end"] - kt["start"], 2), 2.5)
        kt_dur = max(kt_dur, 1.2)
        is_cyan = kt["type"] in ("impact", "price")
        is_italic = kt["type"] == "pivot"
        hero_classes = "kt-hero" + (" kt-cyan" if is_cyan else "") + (" kt-italic" if is_italic else "")
        sub_classes = "kt-sub" + (" kt-italic" if is_italic else "")
        lines.append(f'      <!-- KT {ki+1}: {kt["type"]} — "{kt["text"].strip()[:40]}" -->')
        lines.append(f'      <div id="{kt_id}" class="clip kt-block"')
        lines.append(f'           data-start="{kt["start"]}" data-duration="{kt_dur}" data-track-index="{kt_track}">')
        if sub_text:
            lines.append(f'        <span id="{kt_id}-sub" class="{sub_classes}">{sub_text}</span>')
        lines.append(f'        <span id="{kt_id}-hero" class="{hero_classes}">{hero_text}</span>')
        lines.append(f'      </div>')
        kt_track += 1
    lines.append('')

    # ── Caption bar + groups ──────────────────────────────────────────────────
    lines.append('      <div id="caption-bar"></div>')
    lines.append('      <div id="captions-wrap">')
    for gi, group in enumerate(caption_groups):
        group_words_html = []
        for wi, w in enumerate(group["words"]):
            word_text = w.get("word", w.get("text", "")).strip()
            yellow = " yellow" if is_yellow(word_text) else ""
            group_words_html.append(
                f'<span id="cw-{gi}-{wi}" class="cword{yellow}">{word_text}</span>'
            )
        lines.append(f'        <div id="cg-{gi}" class="cgroup">{" ".join(group_words_html)}</div>')
    lines.append('      </div>')
    lines.append('')

    # ── Watermark ─────────────────────────────────────────────────────────────
    lines.append(f'      <div id="watermark">{channel}</div>')
    lines.append('')

    # ── Fade-to-black overlay ─────────────────────────────────────────────────
    lines.append('      <div id="fade-black"></div>')
    lines.append('')

    # ── GSAP timeline ─────────────────────────────────────────────────────────
    lines.append('    <script>')
    lines.append('      window.__timelines = window.__timelines || {};')
    lines.append('      var tl = gsap.timeline({ paused: true });')
    lines.append('')

    # Watermark entrance
    lines.append('      // Watermark')
    lines.append('      tl.to("#watermark",{opacity:1,duration:0.5,ease:"power2.out"},0.1);')
    lines.append('')

    # Logo entrance
    if has_logo:
        lines.append('      // Logo')
        lines.append('      tl.set("#cc-logo",{x:-40,scale:0.95},0);')
        lines.append('      tl.to("#cc-logo",{opacity:1,x:0,scale:1,duration:0.5,ease:"back.out(1.3)"},0.15);')
        lines.append('')

    # Play card
    lines.append('      // Play card')
    lines.append('      tl.to("#play-card",{opacity:1,scale:1,duration:0.4,ease:"back.out(1.2)"},0.5);')
    lines.append('      tl.to("#play-ring",{rotation:360,duration:8,ease:"none",repeat:Math.ceil(duration/8)-1},0.5);')
    lines.append('')

    # B-roll tweens
    lines.append('      // B-roll')
    transitions_list = TRANSITIONS
    for i, entry in enumerate(broll_plan):
        br_id = f"br-{i}"
        transition = transitions_list[i % len(transitions_list)]
        t_start = entry["timestamp_start"]
        dur_clip = entry["duration"]
        for tw in transition_tweens(br_id, t_start, dur_clip, transition):
            lines.append(f'      {tw}')
    lines.append('')

    # Caption tweens
    lines.append('      // Caption groups — per-word entrance')
    for gi, group in enumerate(caption_groups):
        g_start = group["start"]
        g_end = group["end"]
        g_visible_dur = round(g_end - g_start + 0.3, 2)
        lines.append(f'      tl.set("#cg-{gi}",{{visibility:"visible"}},{g_start});')
        lines.append(f'      tl.to("#cg-{gi}",{{opacity:1,duration:0.15,ease:"power2.out"}},{g_start});')
        for wi, w in enumerate(group["words"]):
            w_start = round(w["start"], 3)
            lines.append(f'      tl.from("#cw-{gi}-{wi}",{{scale:0.85,opacity:0,duration:0.1,ease:"power2.out"}},{w_start});')
        lines.append(f'      tl.to("#cg-{gi}",{{opacity:0,duration:0.1,ease:"power2.in"}},{round(g_end + 0.15, 3)});')
    lines.append('')

    # KT tweens
    lines.append('      // Kinetic typography')
    for ki, kt in enumerate(kt_moments):
        kt_id = f"kt-{ki + 1}"
        t = kt["start"]
        sub_text, _ = kt_lines(kt["text"])
        if sub_text:
            lines.append(f'      tl.from("#{kt_id}-sub",{{y:30,opacity:0,duration:0.35,ease:"power3.out"}},{t});')
        lines.append(f'      tl.from("#{kt_id}-hero",{{y:40,opacity:0,duration:0.4,ease:"power3.out"}},{round(t+0.08,3)});')
    lines.append('')

    # Badges tweens
    lines.append('      // Social proof badges')
    lines.append(f'      tl.to("#badges-frosted",{{opacity:1,duration:0.4,ease:"power2.inOut"}},{badges_start});')
    for bi in range(3):
        b_t = round(badges_start + 0.2 + bi * 0.18, 3)
        lines.append(f'      tl.to("#badge-{bi}",{{opacity:1,scale:1,duration:0.4,ease:"back.out(1.2)"}},{b_t});')
        lines.append(f'      tl.from("#badge-{bi}",{{scale:0.88,y:20}},{b_t});')
    lines.append('')

    # Fade to black
    fade_start = round(duration - 1.0, 3)
    lines.append(f'      // Fade to black')
    lines.append(f'      tl.to("#fade-black",{{opacity:1,duration:1.0,ease:"power2.in"}},{fade_start});')
    lines.append('')

    lines.append("      window.__timelines['main'] = tl;")
    lines.append('    </script>')
    lines.append('    </div>')  # close #root
    lines.append('  </body>')
    lines.append('</html>')

    return "\n".join(lines)


# ── Copy assets into hyperframes/ ───────────────────────────────────────────

def copy_assets(bundle_path: Path, hf_path: Path, broll_plan: list, has_logo: bool, logo_src: Path | None):
    for name in ["source-video.mp4", "source-audio.mp3", "music.mp3"]:
        src = bundle_path / name
        if src.exists():
            shutil.copy2(src, hf_path / name)

    for entry in broll_plan:
        src = bundle_path / entry["filename"]
        if src.exists():
            shutil.copy2(src, hf_path / entry["filename"])

    if has_logo and logo_src and logo_src.exists():
        shutil.copy2(logo_src, hf_path / logo_src.name)

    # Copy SFX from demo-edit if available
    sfx_source = Path("/Users/santiagomunoz/Documents/videosantiyoutube/demo-edit")
    for sfx in ["sfx-whoosh.wav", "sfx-click.wav", "sfx-pop.wav", "sfx-bell.wav", "sfx-tick.wav"]:
        sfx_src = sfx_source / sfx
        if sfx_src.exists() and not (hf_path / sfx).exists():
            shutil.copy2(sfx_src, hf_path / sfx)


# ── Main ────────────────────────────────────────────────────────────────────

def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: build-composition.py <bundle_path> [--logo <path>] [--channel @handle]")

    bundle_path = Path(sys.argv[1]).expanduser().resolve()
    logo_path = None
    channel = BRAND["channel"]

    i = 2
    while i < len(sys.argv):
        if sys.argv[i] == "--logo" and i + 1 < len(sys.argv):
            logo_path = Path(sys.argv[i + 1]).expanduser().resolve()
            i += 2
        elif sys.argv[i] == "--channel" and i + 1 < len(sys.argv):
            channel = sys.argv[i + 1]
            i += 2
        else:
            i += 1

    # Auto-detect logo in bundle
    if logo_path is None:
        for candidate in bundle_path.glob("*.png"):
            logo_path = candidate
            break

    transcript = load_json(bundle_path / "transcript.json")
    broll_plan = load_json(bundle_path / "broll-plan.json")

    words = get_words(transcript)
    duration = float(transcript.get("duration", 0))
    caption_groups = group_words(words, max_per_group=3)
    kt_moments = detect_kt_moments(words)

    has_logo = logo_path is not None and logo_path.exists()
    logo_filename = logo_path.name if has_logo else ""

    print(f"→ Building composition: {duration:.1f}s, {len(broll_plan)} B-roll clips, {len(kt_moments)} KT moments")
    print(f"  caption groups: {len(caption_groups)}")

    html = build_html(
        duration=duration,
        words=words,
        caption_groups=caption_groups,
        broll_plan=broll_plan,
        kt_moments=kt_moments,
        has_logo=has_logo,
        logo_filename=logo_filename,
        channel=channel,
        brand=BRAND,
    )

    hf_path = bundle_path / "hyperframes"
    hf_path.mkdir(parents=True, exist_ok=True)

    (hf_path / "index.html").write_text(html)
    copy_assets(bundle_path, hf_path, broll_plan, has_logo, logo_path)

    # Write hyperframes.json
    (hf_path / "hyperframes.json").write_text(json.dumps({
        "version": "1",
        "compositions": [{"id": "main", "file": "index.html"}]
    }, indent=2))

    print(f"✓ Composition written → {hf_path / 'index.html'}")
    print(f"\nNext steps:")
    print(f"  cd {hf_path}")
    print(f"  npx hyperframes lint")
    print(f"  npx hyperframes preview")
    print(f"  npx hyperframes render --gpu --workers 8 --quality high --output ../output.mp4")


if __name__ == "__main__":
    main()
