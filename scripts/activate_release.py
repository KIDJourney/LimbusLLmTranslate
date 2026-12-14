import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RECEIPT_FILE = "build/public/activate-receipt.json"
USER_AGENT = "LimbusTranslationUpdater/1.0"
DOMAIN = "limbus-cn.deadfish.win"


def write_receipt(run_dir, success, error=None, details=None):
    public_dir = Path(run_dir) / "build/public"
    public_dir.mkdir(parents=True, exist_ok=True)
    receipt_file = public_dir / "activate-receipt.json"
    receipt = {
        "status": "success" if success else "failed",
        "timestamp": time.time(),
        "method": "cloudflare_workers_static_assets",
    }
    if error:
        receipt["error"] = str(error)
    if details:
        receipt.update(details)

    with open(receipt_file, "w", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)


def hash_file(filepath):
    sha256 = hashlib.sha256()
    with open(filepath, "rb") as f:
        while chunk := f.read(8192):
            sha256.update(chunk)
    return sha256.hexdigest()


def verify_updater_zip(updater_zip_path, expected_sha, expected_size):
    print(f"Verifying {updater_zip_path}...")
    actual_size = os.path.getsize(updater_zip_path)
    actual_sha = hash_file(updater_zip_path)

    assert actual_size == expected_size, f"Updater size mismatch: {actual_size} != {expected_size}"
    assert actual_sha == expected_sha, f"Updater SHA mismatch: {actual_sha} != {expected_sha}"

    with zipfile.ZipFile(updater_zip_path, "r") as zf:
        namelist = zf.namelist()
        required_files = [
            "Update-LimbusTranslation.bat",
            "LimbusUpdater.vbs",
            "LimbusUpdater.GUI.ps1",
            "Update-LimbusTranslation.ps1",
            "Install-LimbusTranslation.ps1",
            "README_Updater.md",
        ]
        for req in required_files:
            if req not in namelist:
                raise Exception(f"Missing {req} in updater zip")

        # Verify UA inside scripts
        with zf.open("Update-LimbusTranslation.ps1") as f:
            content = f.read().decode("utf-8")
            if "Invoke-RestMethod -UserAgent 'LimbusTranslationUpdater/1.0'" not in content:
                raise Exception("Missing UserAgent in Invoke-RestMethod")
            if "Invoke-WebRequest -UserAgent 'LimbusTranslationUpdater/1.0'" not in content:
                raise Exception("Missing UserAgent in Invoke-WebRequest")


def verify_remote_url(url: str, expected_sha: str, expected_size: int, timeout: int = 30) -> None:
    print(f"Verifying remote resource: {url}...")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        actual_size = len(data)
        actual_sha = hashlib.sha256(data).hexdigest()
        if actual_size != expected_size or actual_sha != expected_sha:
            raise ValueError(
                f"Mismatch for {url}: size {actual_size}/{expected_size}, sha {actual_sha[:10]}/{expected_sha[:10]}"
            )


def verify_live_manifest(expected_manifest: dict, timeout: int = 15) -> None:
    live_url = f"https://{DOMAIN}/latest.json?ts={int(time.time())}"
    print(f"Verifying live manifest at {live_url}...")
    req = urllib.request.Request(live_url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        live_data = json.loads(resp.read().decode("utf-8"))

    for field in ["version", "source", "package", "updater"]:
        if live_data.get(field) != expected_manifest.get(field):
            raise ValueError(f"Live manifest field mismatch for {field}: live={live_data.get(field)} expected={expected_manifest.get(field)}")


def main():
    parser = argparse.ArgumentParser(description="Activate translation release via Cloudflare Static Site")
    parser.add_argument("--run-dir", default=None, help="Workflow run directory containing build/public")
    parser.add_argument("--dry-run", action="store_true", help="Run in dry-run mode (do not deploy or modify live)")
    args = parser.parse_args()

    raw_run_dir = args.run_dir or os.environ.get("WORKFLOW_RUN_DIR")
    if not raw_run_dir:
        print("Error: Missing --run-dir argument and WORKFLOW_RUN_DIR is not set. Refusing to fallback to root.", file=sys.stderr)
        sys.exit(2)

    run_dir = Path(raw_run_dir).resolve()
    public_dir = run_dir / "build/public"
    if not public_dir.is_dir():
        print(f"Error: Run public directory not found: {public_dir}", file=sys.stderr)
        sys.exit(2)

    latest_path = public_dir / "latest.json"
    receipt_path = public_dir / "upload-receipt.json"

    if not latest_path.is_file() or not receipt_path.is_file():
        print(f"Error: Missing required release metadata in {public_dir}", file=sys.stderr)
        sys.exit(2)

    try:
        # 1. Local verification
        with open(latest_path, "r", encoding="utf-8") as f:
            latest = json.load(f)

        with open(receipt_path, "r", encoding="utf-8") as f:
            receipt = json.load(f)

        assert latest.get("schema_version") == 1, "Invalid schema version"
        assert latest["package"]["url"].startswith("https://limbus-cdn.deadfish.win/"), "Invalid package URL domain"
        assert latest["updater"]["url"].startswith("https://limbus-cdn.deadfish.win/"), "Invalid updater URL domain"

        # Verify sizes, hashes, and URLs match receipt exactly
        assert latest["package"]["sha256"] == receipt["lang_zip"]["sha256"]
        assert latest["package"]["size"] == receipt["lang_zip"]["bytes"]
        assert latest["package"]["url"] == receipt["lang_zip"]["url"]

        assert latest["updater"]["sha256"] == receipt["updater_zip"]["sha256"]
        assert latest["updater"]["size"] == receipt["updater_zip"]["bytes"]
        assert latest["updater"]["url"] == receipt["updater_zip"]["url"]

        # Verify updater.zip comprehensively
        updater_sha = latest["updater"]["sha256"]
        updater_sha_prefix = updater_sha[:12]
        updater_zip_path = public_dir / f"LimbusUpdater-{updater_sha_prefix}.zip"
        if not updater_zip_path.is_file():
            raise FileNotFoundError(f"Updater zip not found in run public dir: {updater_zip_path}")
        verify_updater_zip(str(updater_zip_path), latest["updater"]["sha256"], latest["updater"]["size"])

        # Verify remote ZIP packages on R2
        verify_remote_url(latest["package"]["url"], latest["package"]["sha256"], latest["package"]["size"])
        verify_remote_url(latest["updater"]["url"], latest["updater"]["sha256"], latest["updater"]["size"])

        print("Local verification and remote R2 package checks passed.")

        # 2. Stage static site with run's latest.json and deploy
        from scripts.deploy_static_site import deploy_static_site

        with tempfile.TemporaryDirectory(prefix="stage_site_") as stage_tmp:
            stage_dir = Path(stage_tmp)
            # Copy base site files to staging
            site_src = ROOT / "site"
            for item in site_src.iterdir():
                dest = stage_dir / item.name
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)

            # Overwrite staged latest.json with run's verified latest.json
            shutil.copy2(latest_path, stage_dir / "latest.json")

            deploy_ok = deploy_static_site(stage_dir, run_dir, dry_run=args.dry_run)
            if not deploy_ok:
                raise RuntimeError("deploy_static_site returned failure")

        if not args.dry_run:
            # 3. Post-deploy live verification of manifest
            verify_live_manifest(latest)

            # 4. Synchronize local site/latest.json only on full verified success
            site_target_dir = ROOT / "site"
            site_target_dir.mkdir(parents=True, exist_ok=True)
            with open(site_target_dir / "latest.json", "w", encoding="utf-8") as f:
                json.dump(latest, f, indent=2, ensure_ascii=False)
                f.write("\n")

        write_receipt(run_dir, True, details={"dry_run": args.dry_run})
        print("Activation complete via Cloudflare Static Site.")

    except Exception as e:
        write_receipt(run_dir, False, e)
        print(f"Activation failed: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
