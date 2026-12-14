#!/usr/bin/env python3
"""Deploy static website to Cloudflare Workers Static Assets without VPS fallback.

Supports:
- --site-dir: directory containing static assets to deploy (e.g. site/ or temporary staged dir)
- --run-dir: workflow run directory to write deployment receipt
- --dry-run: simulate wrangler deployment without mutating remote state
- Sanitized receipts: outputs status, asset count, deployed URL without leaking secrets
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SITE_DIR = ROOT / "site"
ZONE_NAME = "deadfish.win"
DOMAIN = "limbus-cn.deadfish.win"


def get_worker_token() -> str:
    token_file = os.path.expanduser("~/.claude/secrets/meme_gen/cloudflare_workers_token")
    if not os.path.isfile(token_file):
        raise FileNotFoundError(f"Cloudflare workers token file not found: {token_file}")
    with open(token_file, "r", encoding="utf-8") as f:
        return f.read().strip()


def write_deploy_receipt(output_dir: Path, success: bool, details: dict) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    receipt_file = output_dir / "site-deploy-receipt.json"
    sanitized = {
        "status": "success" if success else "failed",
        "timestamp": time.time(),
        "domain": DOMAIN,
        **details,
    }
    receipt_file.write_text(json.dumps(sanitized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def compute_site_asset_hashes(site_dir: Path) -> dict[str, str]:
    import hashlib
    hashes = {}
    for p in sorted(site_dir.rglob("*")):
        if p.is_file():
            rel = str(p.relative_to(site_dir))
            h = hashlib.sha256(p.read_bytes()).hexdigest()
            hashes[rel] = h
    return hashes


def deploy_static_site(site_dir: Path, run_dir: Path | None, dry_run: bool = False) -> bool:
    if not site_dir.is_dir():
        raise FileNotFoundError(f"Site directory not found: {site_dir}")

    manifest_file = site_dir / "latest.json"
    index_file = site_dir / "index.html"
    headers_file = site_dir / "_headers"

    if not index_file.is_file():
        raise FileNotFoundError(f"Missing index.html in site dir: {site_dir}")
    if not manifest_file.is_file():
        raise FileNotFoundError(f"Missing latest.json in site dir: {site_dir}")

    asset_hashes = compute_site_asset_hashes(site_dir)
    manifest_data = json.loads(manifest_file.read_text(encoding="utf-8"))
    manifest_version = manifest_data.get("version", "unknown")

    # Safety gate against test manifests or downgraded releases
    if manifest_version.startswith("v1.0.test") or "test" in manifest_version.lower():
        raise ValueError(f"Safety Gate: Refusing to deploy test manifest version: '{manifest_version}'")

    token = get_worker_token()

    with tempfile.TemporaryDirectory(prefix="wrangler_deploy_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        config_path = tmp_path / "wrangler.toml"

        # Absolute path to staged site directory
        abs_site_dir = site_dir.resolve()

        config_content = f"""name = "limbus-site"
compatibility_date = "2026-09-23"

routes = [
  {{ pattern = "{DOMAIN}/*", zone_name = "{ZONE_NAME}" }}
]

[assets]
directory = "{abs_site_dir}"
not_found_handling = "none"
html_handling = "auto-trailing-slash"
"""
        config_path.write_text(config_content, encoding="utf-8")

        env = os.environ.copy()
        env["CLOUDFLARE_API_TOKEN"] = token

        cmd = [
            "npx", "wrangler", "deploy",
            "--config", str(config_path),
        ]
        if dry_run:
            cmd.append("--dry-run")

        print(f"Deploying static site from {site_dir} (dry_run={dry_run})...")
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=180,
        )

        receipt_dir = (run_dir / "build/public") if run_dir else (ROOT / "build/public")
        details = {
            "dry_run": dry_run,
            "returncode": proc.returncode,
            "manifest_version": manifest_version,
            "asset_count": len(asset_hashes),
            "asset_hashes": asset_hashes,
            "stdout_summary": "\n".join(proc.stdout.strip().splitlines()[-5:]) if proc.stdout else "",
            "has_headers": headers_file.is_file(),
        }

        if proc.returncode != 0:
            print(f"Deployment failed:\n{proc.stderr}\n{proc.stdout}", file=sys.stderr)
            write_deploy_receipt(receipt_dir, False, {"error": proc.stderr.strip() or "Deployment returned non-zero code", **details})
            return False

        print("Deployment successful.")
        write_deploy_receipt(receipt_dir, True, details)
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy static site to Cloudflare Workers Static Assets")
    parser.add_argument("--site-dir", default=None, help="Directory containing site assets")
    parser.add_argument("--run-dir", default=None, help="Workflow run directory")
    parser.add_argument("--dry-run", action="store_true", help="Run deployment in dry-run mode without publishing")
    args = parser.parse_args()

    site_path = Path(args.site_dir).resolve() if args.site_dir else DEFAULT_SITE_DIR
    run_dir = Path(args.run_dir).resolve() if args.run_dir else None

    success = deploy_static_site(site_path, run_dir, dry_run=args.dry_run)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
