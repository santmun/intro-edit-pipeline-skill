#!/usr/bin/env python3
"""
generate-broll.py — Generate B-roll images using Kie AI Nano Banana 2.

Usage: python3 generate-broll.py <bundle_path>

Reads:  <bundle_path>/broll-plan.json
Writes: <bundle_path>/img-{slug}.jpg  for each entry

API:
  POST https://api.kie.ai/api/v1/jobs/createTask
  GET  https://api.kie.ai/api/v1/jobs/recordInfo?taskId=X

Requires:
  - KIE_AI_API_KEY in ~/.config/broll-for-video/keys.env
"""

import sys
import json
import time
import urllib.request
import urllib.error
from pathlib import Path


KIE_BASE = "https://api.kie.ai"


def load_api_key() -> str:
    keys_file = Path.home() / ".config" / "broll-for-video" / "keys.env"
    if not keys_file.exists():
        sys.exit(f"ERROR: keys file not found at {keys_file}")
    for line in keys_file.read_text().splitlines():
        if line.startswith("KIE_AI_API_KEY="):
            return line.split("=", 1)[1].strip()
    sys.exit("ERROR: KIE_AI_API_KEY not in keys file")


def kie_post(endpoint: str, payload: dict, api_key: str) -> dict:
    url = f"{KIE_BASE}{endpoint}"
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Api-Key": api_key, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def kie_get(endpoint: str, api_key: str) -> dict:
    url = f"{KIE_BASE}{endpoint}"
    req = urllib.request.Request(url, headers={"Api-Key": api_key})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read())


def create_task(prompt: str, api_key: str) -> str:
    payload = {
        "model": "nano-banana-2",
        "taskType": "IMAGE_GENERATE",
        "inputJson": {
            "prompt": prompt,
            "aspectRatio": "16:9",
        },
    }
    result = kie_post("/api/v1/jobs/createTask", payload, api_key)
    task_id = result.get("data", {}).get("taskId")
    if not task_id:
        raise RuntimeError(f"No taskId in response: {result}")
    return task_id


def poll_task(task_id: str, api_key: str, timeout: int = 180) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        resp = kie_get(f"/api/v1/jobs/recordInfo?taskId={task_id}", api_key)
        data = resp.get("data", {})
        state = data.get("state", "")
        if state == "success":
            urls = data.get("resultJson", {}).get("resultUrls", [])
            if urls:
                return urls[0]
            raise RuntimeError(f"Task succeeded but no resultUrls: {data}")
        if state in ("failed", "error"):
            raise RuntimeError(f"Task failed: {data}")
        print(f"    polling... state={state}")
        time.sleep(4)
    raise TimeoutError(f"Task {task_id} did not complete in {timeout}s")


def download(url: str, dest: Path):
    with urllib.request.urlopen(url, timeout=60) as resp:
        dest.write_bytes(resp.read())


def main():
    if len(sys.argv) < 2:
        sys.exit("Usage: generate-broll.py <bundle_path>")

    bundle_path = Path(sys.argv[1]).expanduser().resolve()
    plan_file = bundle_path / "broll-plan.json"

    if not plan_file.exists():
        sys.exit(f"ERROR: broll-plan.json not found in {bundle_path}")

    plan = json.loads(plan_file.read_text())
    api_key = load_api_key()

    print(f"→ Generating {len(plan)} B-roll images via Kie AI Nano Banana 2")

    for entry in plan:
        dest = bundle_path / entry["filename"]
        if dest.exists():
            print(f"  [{entry['id']}] ✓ already exists, skipping")
            continue

        print(f"  [{entry['id']}] \"{entry['transcript_excerpt']}\"")
        print(f"         prompt: {entry['prompt'][:80]}...")

        try:
            task_id = create_task(entry["prompt"], api_key)
            print(f"         taskId: {task_id}")
            image_url = poll_task(task_id, api_key)
            download(image_url, dest)
            print(f"         ✓ saved → {dest.name}")
        except Exception as e:
            print(f"         ✗ FAILED: {e}", file=sys.stderr)
            entry["error"] = str(e)

        time.sleep(1)  # be polite between requests

    # Save updated plan with any errors
    plan_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2))
    generated = sum(1 for e in plan if (bundle_path / e["filename"]).exists())
    print(f"\n✓ {generated}/{len(plan)} images generated in {bundle_path}")


if __name__ == "__main__":
    main()
