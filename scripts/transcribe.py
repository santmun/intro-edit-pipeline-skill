#!/usr/bin/env python3
"""
transcribe.py — Transcribe a video file using OpenAI Whisper API (word-level timestamps).

Usage: python3 transcribe.py <video_path> <bundle_path>

Outputs:
  <bundle_path>/transcript.json  — verbose_json with word-level timestamps
  <bundle_path>/transcript.txt   — plain text for quick review

Requires:
  - OPENAI_API_KEY in ~/.config/broll-for-video/keys.env
  - ffmpeg in PATH
"""

import sys
import os
import json
import subprocess
import tempfile
from pathlib import Path


def load_api_key():
    keys_file = Path.home() / ".config" / "broll-for-video" / "keys.env"
    if not keys_file.exists():
        sys.exit(f"ERROR: keys file not found at {keys_file}")
    for line in keys_file.read_text().splitlines():
        if line.startswith("OPENAI_API_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit("ERROR: OPENAI_API_KEY not in keys file")


def extract_audio(video_path: Path, out_path: Path):
    subprocess.check_call([
        "ffmpeg", "-y", "-loglevel", "error",
        "-i", str(video_path),
        "-ac", "1", "-ar", "16000",
        "-c:a", "libmp3lame", "-b:a", "64k",
        str(out_path),
    ])


def transcribe(audio_path: Path, api_key: str) -> dict:
    try:
        from openai import OpenAI
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--quiet", "openai"])
        from openai import OpenAI

    client = OpenAI(api_key=api_key)
    with open(audio_path, "rb") as f:
        resp = client.audio.transcriptions.create(
            model="whisper-1",
            file=f,
            response_format="verbose_json",
            timestamp_granularities=["word", "segment"],
            language="es",
        )
    return resp.model_dump()


def main():
    if len(sys.argv) < 3:
        sys.exit("Usage: transcribe.py <video_path> <bundle_path>")

    video_path = Path(sys.argv[1]).expanduser().resolve()
    bundle_path = Path(sys.argv[2]).expanduser().resolve()

    if not video_path.exists():
        sys.exit(f"ERROR: video not found: {video_path}")

    bundle_path.mkdir(parents=True, exist_ok=True)
    api_key = load_api_key()

    print(f"→ Extracting audio from {video_path.name}...")
    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
        audio_path = Path(tmp.name)

    try:
        extract_audio(video_path, audio_path)
        print(f"  audio: {audio_path.stat().st_size / 1024 / 1024:.1f} MB")

        print("→ Transcribing with Whisper API (es)...")
        result = transcribe(audio_path, api_key)

        (bundle_path / "transcript.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2)
        )
        (bundle_path / "transcript.txt").write_text(result.get("text", "") + "\n")

        n_words = len(result.get("words", []))
        duration = result.get("duration", 0)
        print(f"✓ {n_words} words, {duration:.1f}s")
        print(f"  → {bundle_path / 'transcript.json'}")
    finally:
        if audio_path.exists():
            audio_path.unlink()


if __name__ == "__main__":
    main()
