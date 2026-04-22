#!/usr/bin/env python3
"""
generate-music.py — Generate background music using Suno API.

Usage: python3 generate-music.py <bundle_path>

Reads:  <bundle_path>/transcript.txt  (to detect vibe)
Writes: <bundle_path>/music.mp3

Vibe detection (from transcript text):
  energetic  → "upbeat lo-fi hip hop, Spanish YouTube intro, 120 BPM"
  reflective → "cinematic ambient piano, soft atmospheric, 80 BPM"
  tutorial   → "neutral upbeat background, clear instrumental, 100 BPM"
  default    → "modern lo-fi instrumental, YouTube intro background, 100 BPM"

Requires:
  - SUNO_API_KEY in ~/.config/broll-for-video/keys.env
"""

import sys
import json
import time
import urllib.request
from pathlib import Path
import re


SUNO_BASE = "https://studio-api.suno.ai"

VIBE_PROMPTS = {
    "energetic": "upbeat lo-fi hip hop instrumental, Spanish YouTube intro energy, positive motivation, 120 BPM, no vocals",
    "reflective": "cinematic ambient piano, soft atmospheric background, contemplative mood, 80 BPM, no vocals",
    "tutorial": "clean neutral upbeat background instrumental, YouTube tutorial music, focused calm, 100 BPM, no vocals",
    "default": "modern lo-fi instrumental background, YouTube intro background music, upbeat positive, 100 BPM, no vocals",
}

ENERGETIC_KEYWORDS = r"\b(increíble|increible|wow|brutal|nunca|imposible|revoluciona|cambio|transformó|mejor|alucinante|rápido|instantáneo|automatiza)\b"
REFLECTIVE_KEYWORDS = r"\b(pensé|pensé|reconsideré|convencido|creía|difícil|complejo|siempre|antes|ahora|cambió todo)\b"
TUTORIAL_KEYWORDS = r"\b(paso|pasos|instalar|configurar|cómo|tutorial|aprender|empezar|hacer clic|vas a)\b"


def load_api_key() -> str:
    keys_file = Path.home() / ".config" / "broll-for-video" / "keys.env"
    if not keys_file.exists():
        sys.exit(f"ERROR: keys file not found at {keys_file}")
    for line in keys_file.read_text().splitlines():
        if line.startswith("SUNO_API_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit("ERROR: SUNO_API_KEY not in keys file")


def detect_vibe(text: str) -> str:
    text_lower = text.lower()
    scores = {
        "energetic": len(re.findall(ENERGETIC_KEYWORDS, text_lower, re.IGNORECASE)),
        "reflective": len(re.findall(REFLECTIVE_KEYWORDS, text_lower, re.IGNORECASE)),
        "tutorial": len(re.findall(TUTORIAL_KEYWORDS, text_lower, re.IGNORECASE)),
    }
    best = max(scores, key=scores.get)
    if scores[best] == 0:
        return "default"
    return best


def suno_post(endpoint: str, payload: dict, api_key: str) -> dict:
    url = f"{SUNO_BASE}{endpoint}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def suno_get(endpoint: str, api_key: str) -> dict:
    url = f"{SUNO_BASE}{endpoint}"
    req = urllib.request.Request(
        url, headers={"Authorization": f"Bearer {api_key}"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def generate_and_download(prompt: str, duration: float, api_key: str, dest: Path):
    print(f"  prompt: {prompt[:80]}...")

    payload = {
        "prompt": prompt,
        "make_instrumental": True,
        "mv": "chirp-v3-5",
    }

    result = suno_post("/api/generate/v2/", payload, api_key)
    clips = result.get("clips") or result.get("data", {}).get("clips", [])

    if not clips:
        raise RuntimeError(f"No clips in Suno response: {result}")

    clip_id = clips[0].get("id")
    print(f"  clip_id: {clip_id}, waiting for audio_url...")

    # Poll until audio_url is ready
    deadline = time.time() + 300
    audio_url = None
    while time.time() < deadline:
        status_resp = suno_get(f"/api/clip/{clip_id}", api_key)
        clip_data = status_resp.get("clip") or status_resp
        audio_url = clip_data.get("audio_url")
        status = clip_data.get("status", "")
        if audio_url and status in ("complete", "streaming"):
            break
        print(f"  polling... status={status}")
        time.sleep(5)

    if not audio_url:
        raise TimeoutError(f"Suno clip {clip_id} did not complete in time")

    print(f"  downloading from {audio_url[:60]}...")
    with urllib.request.urlopen(audio_url, timeout=120) as resp:
        dest.write_bytes(resp.read())


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: generate-music.py <bundle_path>")

    bundle_path = Path(sys.argv[1]).expanduser().resolve()
    dest = bundle_path / "music.mp3"

    if dest.exists():
        print(f"✓ music.mp3 already exists in bundle, skipping generation")
        print(f"  Delete {dest} to regenerate")
        return

    transcript_txt = bundle_path / "transcript.txt"
    text = transcript_txt.read_text() if transcript_txt.exists() else ""
    duration = 90.0  # default; ideally read from transcript.json

    transcript_json = bundle_path / "transcript.json"
    if transcript_json.exists():
        t = json.loads(transcript_json.read_text())
        duration = float(t.get("duration", 90))

    vibe = detect_vibe(text)
    prompt = VIBE_PROMPTS[vibe]
    print(f"→ Detected vibe: {vibe}")
    print(f"→ Generating {duration:.0f}s music via Suno API...")

    api_key = load_api_key()

    try:
        generate_and_download(prompt, duration, api_key, dest)
        print(f"✓ music.mp3 saved → {dest}")
    except Exception as e:
        print(f"✗ Suno generation failed: {e}", file=sys.stderr)
        print("  → You can manually place a music.mp3 in the bundle folder", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
