#!/usr/bin/env python3
"""Standalone Updater Release Preparation & Publish Tool.

Features:
- Clones live production latest.json (via HTTPS), saving original-live.json.
- Builds updater zip using create_updater_zip (with single BOM).
- Prepares local staging directory under .workflow-runs or custom run_dir with:
  - build/public/original-live.json (snapshot of live manifest before prepare)
  - build/public/latest.json (with updated updater metadata, other fields identical)
  - build/public/LimbusUpdater-<prefix>.zip
  - build/public/upload-receipt.json (compatible with activate_release.py)
- In publish:
  - Validates local updater zip hash & size against manifest.
  - Re-reads current live manifest and compares all non-updater fields (including notes)
    against original-live.json to prevent racing with any concurrent translation release.
  - Uses check_remote_object(key, sha, size), upload_to_r2(path, key, token), and
    verify_upload(url, sha, size) with GET check before finalizing receipt.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
import urllib.request

ROOT = Path(__file__).resolve().parent.parent

# Re-use helpers from publish_cloudflare
sys.path.insert(0, str(ROOT / "scripts"))
from publish_cloudflare import (
    BUCKET,
    CUSTOM_DOMAIN,
    USER_AGENT,
    check_remote_object,
    create_updater_zip,
    get_token,
    hash_file,
    upload_to_r2,
    verify_upload,
)

LIVE_MANIFEST_URL = "https://limbus-cn.deadfish.win/latest.json"


def fetch_live_manifest() -> dict:
    req = urllib.request.Request(LIVE_MANIFEST_URL)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Cache-Control", "no-cache")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
            return json.loads(data.decode("utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Failed to fetch live manifest from {LIVE_MANIFEST_URL}: {exc}")


def prepare_updater_release(run_dir: Path) -> dict:
    print(f"Preparing updater release in {run_dir}...")
    run_public = run_dir / "build/public"
    run_public.mkdir(parents=True, exist_ok=True)

    # 1. Fetch live manifest and save original snapshot
    live_manifest = fetch_live_manifest()
    original_live_file = run_public / "original-live.json"
    original_live_file.write_text(json.dumps(live_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Saved original live snapshot to {original_live_file} (version: {live_manifest.get('version')})")

    # 2. Package updater zip
    temp_zip = run_public / "temp_updater.zip"
    updater_sha, updater_size = create_updater_zip(temp_zip)
    updater_prefix = updater_sha[:12]
    updater_filename = f"LimbusUpdater-{updater_prefix}.zip"
    updater_path = run_public / updater_filename

    if updater_path.exists():
        updater_path.unlink()
    temp_zip.rename(updater_path)
    print(f"Created updater zip: {updater_path} (SHA: {updater_sha}, Size: {updater_size})")

    # 3. Clone manifest and only update updater section
    new_manifest = dict(live_manifest)
    updater_key = f"updater/{updater_prefix}/LimbusUpdater.zip"
    updater_url = f"https://{CUSTOM_DOMAIN}/{updater_key}?v={updater_prefix}"

    new_manifest["updater"] = {
        "url": updater_url,
        "sha256": updater_sha,
        "size": updater_size,
    }

    latest_dest = run_public / "latest.json"
    latest_dest.write_text(json.dumps(new_manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Staged updated latest.json at {latest_dest}")

    # 4. Create draft upload receipt (pre-upload)
    receipt = {
        "status": "prepared",
        "timestamp": time.time(),
        "run_dir": str(run_dir),
        "version": live_manifest.get("version"),
        "lang_zip": {
            "key": f"releases/{live_manifest['version']}/{live_manifest['package']['sha256'][:12]}/LimbusTranslation.zip",
            "sha256": live_manifest["package"]["sha256"],
            "bytes": live_manifest["package"]["size"],
            "url": live_manifest["package"]["url"],
        },
        "updater_zip": {
            "key": updater_key,
            "sha256": updater_sha,
            "bytes": updater_size,
            "url": updater_url,
        },
    }

    receipt_file = run_public / "upload-receipt.json"
    receipt_file.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"Staged upload-receipt.json at {receipt_file}")

    # Also stage in run_dir/build/latest.json for consistency
    (run_dir / "build").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(latest_dest, run_dir / "build/latest.json")

    return receipt


def publish_updater_release(run_dir: Path) -> int:
    public_dir = run_dir / "build/public"
    receipt_path = public_dir / "upload-receipt.json"
    latest_path = public_dir / "latest.json"
    original_live_path = public_dir / "original-live.json"

    if not receipt_path.is_file() or not latest_path.is_file() or not original_live_path.is_file():
        print(f"Error: Missing prepared artifacts in {public_dir}", file=sys.stderr)
        return 2

    receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
    local_manifest = json.loads(latest_path.read_text(encoding="utf-8"))
    original_live = json.loads(original_live_path.read_text(encoding="utf-8"))

    # 1. Verify local updater zip existence, hash and size
    updater_info = receipt["updater_zip"]
    updater_sha = updater_info["sha256"]
    updater_key = updater_info["key"]
    updater_size = updater_info["bytes"]
    updater_url = updater_info["url"]
    updater_file = public_dir / f"LimbusUpdater-{updater_sha[:12]}.zip"

    if not updater_file.is_file():
        print(f"Error: Updater artifact not found: {updater_file}", file=sys.stderr)
        return 2

    actual_size = os.path.getsize(updater_file)
    actual_sha = hash_file(updater_file)
    if actual_size != updater_size or actual_sha != updater_sha:
        print(f"Error: Local updater file mismatch. Expected {updater_sha}/{updater_size}, got {actual_sha}/{actual_size}", file=sys.stderr)
        return 2

    # Verify local_manifest consistency
    if "updater" not in local_manifest:
        print("Error: local_manifest is missing 'updater' field", file=sys.stderr)
        return 2

    local_updater = local_manifest["updater"]
    if (
        local_updater.get("url") != updater_url
        or local_updater.get("sha256") != updater_sha
        or local_updater.get("size") != updater_size
    ):
        print(
            f"Error: local_manifest[updater] mismatch with receipt: {local_updater} != {updater_url}/{updater_sha}/{updater_size}",
            file=sys.stderr,
        )
        return 2

    local_non_updater = {k: v for k, v in local_manifest.items() if k != "updater"}
    orig_non_updater = {k: v for k, v in original_live.items() if k != "updater"}
    if local_non_updater != orig_non_updater:
        print(
            f"Error: local_manifest non-updater fields differ from original_live snapshot!",
            file=sys.stderr,
        )
        return 2

    # 2. Re-read current live latest.json and verify all non-updater fields match original snapshot
    print(f"Fetching current live manifest to verify no concurrent changes...")
    current_live = fetch_live_manifest()

    curr_non_updater = {k: v for k, v in current_live.items() if k != "updater"}
    if orig_non_updater != curr_non_updater:
        print(
            "Error: Live manifest non-updater fields changed since prepare!",
            file=sys.stderr,
        )
        print("Refusing to publish to prevent overwriting concurrent release. Re-run prepare.", file=sys.stderr)
        return 2

    # 3. Check whether object already exists on remote with matching hash
    token = get_token()
    remote_exists = False
    try:
        remote_exists = check_remote_object(updater_key, updater_sha, updater_size)
    except Exception as exc:
        print(f"Error checking remote object: {exc}", file=sys.stderr)
        return 2

    if not remote_exists:
        print(f"Uploading {updater_file} to R2 key {updater_key}...")
        success = upload_to_r2(updater_file, updater_key, token)
        if not success:
            print("Error: Uploading updater zip to R2 failed.", file=sys.stderr)
            return 1
    else:
        print(f"Object at {updater_key} already exists with exact hash/size. Reusing.")

    # 4. Verify upload via real GET
    print(f"Verifying uploaded object via GET at {updater_url}...")
    if not verify_upload(updater_url, updater_sha, updater_size):
        print(f"Error: Verification of uploaded object failed at {updater_url}", file=sys.stderr)
        return 1

    # 5. Finalize upload receipt
    receipt["status"] = "uploaded"
    receipt["uploaded_at"] = time.time()
    receipt_path.write_text(json.dumps(receipt, indent=2), encoding="utf-8")
    print(f"Updater uploaded and verified successfully. Receipt finalized at {receipt_path}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Standalone updater release tool")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prep_parser = subparsers.add_parser("prepare", help="Prepare updater release artifacts locally")
    prep_parser.add_argument("--run-dir", default=None, help="Directory to store prepared build")

    pub_parser = subparsers.add_parser("publish", help="Publish prepared updater release to R2")
    pub_parser.add_argument("--run-dir", required=True, help="Directory containing prepared build/public")

    args = parser.parse_args()

    if args.command == "prepare":
        if args.run_dir:
            run_dir = Path(args.run_dir).resolve()
        else:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            run_dir = ROOT / f".workflow-runs/updater-release-{stamp}"
        prepare_updater_release(run_dir)
        print(f"\nPREPARATION_COMPLETE: run_dir={run_dir}")

    elif args.command == "publish":
        run_dir = Path(args.run_dir).resolve()
        ret = publish_updater_release(run_dir)
        sys.exit(ret)


if __name__ == "__main__":
    main()
