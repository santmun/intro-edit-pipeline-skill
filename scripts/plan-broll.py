#!/usr/bin/env python3
"""
plan-broll.py — Analyze transcript and produce a B-roll plan.

Usage: python3 plan-broll.py <bundle_path> [--count N]

Reads:  <bundle_path>/transcript.json
Writes: <bundle_path>/broll-plan.json

Each entry:
  {
    "id": "broll-01",
    "slug": "no-software-capcut",        # 3-word filename slug
    "timestamp_start": 6.68,             # matched to transcript
    "timestamp_end": 9.76,
    "prompt": "...",                      # Kie AI prompt
    "transcript_excerpt": "sin abrir CapCut"
  }
"""

import sys
import json
import re
from pathlib import Path


# Density table: target N images per duration bracket
DENSITY_TABLE = [
    (0, 60, 10),
    (60, 90, 14),
    (90, 120, 18),
    (120, 180, 24),
    (180, 300, 32),
    (300, float("inf"), 45),
]

# Whiteboard doodle prompt suffix (always appended)
DOODLE_SUFFIX = (
    "hand-drawn whiteboard illustration, stick figures, doodle style, "
    "black pen lines on white background, simple clean sketch, no color fills, "
    "marker drawing, educational diagram"
)

# Stopwords to strip when building slug
STOPWORDS = {
    "a", "al", "de", "del", "el", "en", "es", "esta", "este", "ha", "han",
    "la", "las", "le", "lo", "los", "me", "mi", "muy", "no", "o", "para",
    "pero", "por", "que", "se", "si", "sin", "su", "sus", "te", "todo",
    "un", "una", "y", "ya", "yo", "también", "más", "con", "fue",
}

# Keywords that signal a high-value B-roll moment
HIGH_VALUE_PATTERNS = [
    # Negation + tool  → "sin software", "sin abrir CapCut"
    (r"\bsin\b[\s\w]{3,30}", "no-{word}-needed"),
    # Numbers + money/percent
    (r"\b\$?\d+[\s]*(dólares|pesos|%|USD)\b", "price-{word}"),
    # Brand names
    (r"\b(Claude Code|HyperFrames|HeyGen|CapCut|Suno|OpenAI|ChatGPT|Whisper)\b", "brand-{word}"),
    # Action verbs
    (r"\b(editó|editada|editado|editar|genera|generado|automatiza|automatizado|crea|creó)\b", "action-{word}"),
    # Ordinals
    (r"\b(primer[oa]?|segundo|tercero|primer paso|segundo paso|tercer paso)\b", "step-{word}"),
    # Impact words
    (r"\b(gratis|gratuito|gratuita|rápido|instantáneo|automático|100%|fácil)\b", "impact-{word}"),
    # Community / audience
    (r"\b(comunidad|miembros|seguidores|suscriptores|canal|YouTube)\b", "community-{word}"),
    # Time references
    (r"\b(horas?|días?|semanas?|meses?|minutos?)\b", "time-{word}"),
]

# English concept translations for Kie AI prompts
CONCEPT_TRANSLATIONS = {
    "sin abrir": "editing without software",
    "capcut": "video editing app",
    "editar video": "video editing process",
    "inteligencia artificial": "AI robot brain",
    "gratis": "free money zero cost",
    "comunidad": "online community people",
    "miembros": "group members community",
    "youtube": "youtube play button video",
    "redes sociales": "social media icons phone",
    "automatizar": "robot automation gears",
    "herramienta": "tool wrench gear",
    "claude code": "AI coding assistant terminal",
    "hyperframes": "video frame composition timeline",
    "edición": "video editing timeline",
    "desde cero": "starting from zero",
    "pro": "professional expert star",
    "resultado": "results achievement success",
    "proceso": "workflow process steps",
    "escala": "scaling growth chart",
    "redes": "social network connections",
    "método": "method steps diagram",
    "dos métodos": "two methods comparison",
    "antes después": "before after comparison",
    "mind blown": "explosion brain surprise",
    "reconsideré": "changing mind opinion flip",
    "convencido": "convinced persuaded thumbs up",
    "reemplazar": "replacement swap arrows",
}


def load_transcript(bundle_path: Path) -> dict:
    p = bundle_path / "transcript.json"
    if not p.exists():
        sys.exit(f"ERROR: transcript.json not found in {bundle_path}")
    return json.loads(p.read_text())


def get_words(transcript: dict) -> list[dict]:
    words = transcript.get("words", [])
    if not words:
        # Fallback: extract from segments
        for seg in transcript.get("segments", []):
            for w in seg.get("words", []):
                words.append({"word": w.get("word", ""), "start": w.get("start", 0), "end": w.get("end", 0)})
    return words


def get_duration(transcript: dict) -> float:
    return float(transcript.get("duration", 0))


def target_count(duration: float, override: int = None) -> int:
    if override:
        return override
    for lo, hi, n in DENSITY_TABLE:
        if lo <= duration < hi:
            return n
    return 14


def full_text(words: list) -> str:
    return " ".join(w.get("word", w.get("text", "")).strip() for w in words)


def find_high_value_moments(words: list, n: int) -> list[dict]:
    """
    Identify N timestamps where B-roll would be most impactful.
    Strategy: score every 3-word window, pick top N evenly distributed.
    """
    text = full_text(words)
    # Build windows of ~4 words centered at each word
    windows = []
    for i in range(len(words)):
        chunk_words = words[max(0, i-1):i+4]
        chunk_text = " ".join(w.get("word", w.get("text", "")).strip() for w in chunk_words)
        score = 0
        for pattern, _ in HIGH_VALUE_PATTERNS:
            if re.search(pattern, chunk_text, re.IGNORECASE):
                score += 1
        windows.append({
            "index": i,
            "text": chunk_text,
            "start": words[i].get("start", 0),
            "score": score,
        })

    # Sort by score desc, then ensure even distribution across timeline
    duration = words[-1].get("end", 0) if words else 60
    bucket_size = duration / n

    selected = []
    used_buckets = set()

    # First pass: pick highest-score per bucket
    scored = sorted(windows, key=lambda w: -w["score"])
    for w in scored:
        bucket = int(w["start"] / bucket_size)
        if bucket not in used_buckets and w["start"] >= 2.0:  # skip first 2s (logo area)
            selected.append(w)
            used_buckets.add(bucket)
        if len(selected) >= n:
            break

    # Second pass: fill empty buckets evenly
    if len(selected) < n:
        for bucket in range(n):
            if bucket in used_buckets:
                continue
            target_time = bucket * bucket_size + bucket_size / 2
            closest = min(windows, key=lambda w: abs(w["start"] - target_time))
            if closest not in selected and closest["start"] >= 2.0:
                selected.append(closest)
                used_buckets.add(bucket)
            if len(selected) >= n:
                break

    return sorted(selected, key=lambda w: w["start"])[:n]


def build_slug(text: str) -> str:
    words = re.findall(r"[a-záéíóúüñA-ZÁÉÍÓÚÜÑ]+", text.lower())
    words = [w for w in words if w not in STOPWORDS][:3]
    slug = "-".join(words) if words else "scene"
    return re.sub(r"-+", "-", slug).strip("-")


def build_prompt(excerpt: str) -> str:
    excerpt_lower = excerpt.lower()
    # Try concept translation first
    for key, concept in CONCEPT_TRANSLATIONS.items():
        if key in excerpt_lower:
            return f"{concept}, {DOODLE_SUFFIX}"
    # Fallback: use the words themselves translated loosely
    clean = re.sub(r"[^\w\s]", "", excerpt).strip()
    return f"{clean} concept diagram, {DOODLE_SUFFIX}"


def get_end_time(words: list, start_idx: int, next_start: float, duration: float) -> float:
    clip_duration = min(4.0, max(2.5, (next_start - words[start_idx]["start"]) * 0.85))
    return round(words[start_idx]["start"] + clip_duration, 2)


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: plan-broll.py <bundle_path> [--count N]")

    bundle_path = Path(sys.argv[1]).expanduser().resolve()
    override_count = None
    for i, arg in enumerate(sys.argv[2:], 2):
        if arg == "--count" and i + 1 < len(sys.argv):
            override_count = int(sys.argv[i + 1])

    transcript = load_transcript(bundle_path)
    words = get_words(transcript)
    duration = get_duration(transcript)

    n = target_count(duration, override_count)
    print(f"→ Video duration: {duration:.1f}s → planning {n} B-roll images")

    moments = find_high_value_moments(words, n)

    plan = []
    for i, moment in enumerate(moments):
        next_start = moments[i + 1]["start"] if i + 1 < len(moments) else duration
        t_start = round(moment["start"], 2)
        t_end = get_end_time(words, moment["index"], next_start, duration)
        slug = build_slug(moment["text"])
        prompt = build_prompt(moment["text"])
        plan.append({
            "id": f"broll-{i+1:02d}",
            "slug": slug,
            "filename": f"img-{slug}.jpg",
            "timestamp_start": t_start,
            "timestamp_end": t_end,
            "duration": round(t_end - t_start, 2),
            "prompt": prompt,
            "transcript_excerpt": moment["text"].strip(),
            "score": moment["score"],
        })
        print(f"  [{i+1:02d}] t={t_start:.1f}s  \"{moment['text'].strip()}\"  → {slug}")

    out = bundle_path / "broll-plan.json"
    out.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    print(f"\n✓ broll-plan.json written: {len(plan)} images")
    print(f"  → {out}")
    print("\nReview and edit broll-plan.json if needed, then run generate-broll.py")


if __name__ == "__main__":
    main()
