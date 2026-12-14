"""Tests for Cloudflare pure CDN static site deployment and activation without VPS."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]


class CdnDeploymentTests(unittest.TestCase):
    def test_headers_file_contains_short_and_immutable_rules(self):
        headers_path = ROOT / "site/_headers"
        self.assertTrue(headers_path.is_file())
        content = headers_path.read_text(encoding="utf-8")
        self.assertIn("/latest.json", content)
        self.assertIn("max-age=60", content)
        self.assertIn("/assets/*", content)
        self.assertIn("max-age=3600", content)
        self.assertIn("X-Content-Type-Options: nosniff", content)

    def test_deploy_static_site_dry_run_success(self):
        # Unit test with mock to ensure NO real network or real token needed
        from scripts.deploy_static_site import deploy_static_site
        with tempfile.TemporaryDirectory() as td:
            run_dir = Path(td)
            with patch("scripts.deploy_static_site.get_worker_token", return_value="mock_token_12345"), \
                 patch("subprocess.run") as mock_subproc:
                mock_subproc.return_value = subprocess.CompletedProcess(
                    args=["npx", "wrangler", "deploy", "--dry-run"],
                    returncode=0,
                    stdout="Dry-run success\n✨ Read 8 files from the assets directory",
                    stderr=""
                )
                success = deploy_static_site(ROOT / "site", run_dir, dry_run=True)
                self.assertTrue(success)
                receipt = run_dir / "build/public/site-deploy-receipt.json"
                self.assertTrue(receipt.is_file())
                data = json.loads(receipt.read_text(encoding="utf-8"))
                self.assertEqual(data.get("status"), "success")
                self.assertTrue(data.get("dry_run"))
                self.assertEqual(data.get("domain"), "limbus-cn.deadfish.win")
                self.assertIn("asset_hashes", data)
                self.assertGreater(data.get("asset_count", 0), 0)

    def test_activate_release_cli_success_path_mocked(self):
        from scripts.publish_cloudflare import create_updater_zip

        # Pre-condition: assert real site/latest.json exists and capture its exact bytes
        real_latest_file = ROOT / "site/latest.json"
        real_bytes_before = real_latest_file.read_bytes()

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            fake_root = base / "fake_repo"
            fake_site = fake_root / "site"
            fake_site.mkdir(parents=True)
            # Copy minimal files to fake_site
            (fake_site / "index.html").write_text("<html>mock</html>", encoding="utf-8")
            (fake_site / "_headers").write_text("/*\n  X-Frame-Options: DENY", encoding="utf-8")
            (fake_site / "latest.json").write_text(json.dumps({"version": "2026092802.02504079.e86b8c53"}), encoding="utf-8")

            run_dir = base / "test_run"
            public_dir = run_dir / "build/public"
            public_dir.mkdir(parents=True)

            updater_path = base / "temp_up.zip"
            up_sha, up_size = create_updater_zip(updater_path)
            prefix = up_sha[:12]
            shutil.copy2(updater_path, public_dir / f"LimbusUpdater-{prefix}.zip")

            manifest = {
                "schema_version": 1,
                "version": "2026092802.02504079.mocked",
                "source": {"raw_version": "windows-sha256:02504079", "chinese_release": "2026092802"},
                "package": {
                    "url": "https://limbus-cdn.deadfish.win/releases/v1/pkg.zip",
                    "sha256": "a" * 64,
                    "size": 500,
                },
                "updater": {
                    "url": "https://limbus-cdn.deadfish.win/updater/up.zip",
                    "sha256": up_sha,
                    "size": up_size,
                },
                "notes": "mocked test",
            }
            receipt = {
                "lang_zip": {
                    "url": manifest["package"]["url"],
                    "sha256": manifest["package"]["sha256"],
                    "bytes": manifest["package"]["size"],
                },
                "updater_zip": {
                    "url": manifest["updater"]["url"],
                    "sha256": up_sha,
                    "bytes": up_size,
                },
            }

            (public_dir / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (public_dir / "upload-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

            # Mock network, deploy AND redirect ROOT to fake_root so real site is never touched
            with patch("scripts.activate_release.ROOT", fake_root), \
                 patch("scripts.activate_release.verify_remote_url"), \
                 patch("scripts.activate_release.verify_live_manifest"), \
                 patch("scripts.deploy_static_site.deploy_static_site", return_value=True):

                from scripts.activate_release import main
                with patch("sys.argv", ["scripts/activate_release.py", "--run-dir", str(run_dir)]):
                    main()

                # Verify activation receipt was written in isolated run_dir
                act_receipt = public_dir / "activate-receipt.json"
                self.assertTrue(act_receipt.is_file())
                act_data = json.loads(act_receipt.read_text(encoding="utf-8"))
                self.assertEqual(act_data.get("status"), "success")
                self.assertEqual(act_data.get("method"), "cloudflare_workers_static_assets")

                # Verify fake site received the update
                fake_latest = json.loads((fake_site / "latest.json").read_text(encoding="utf-8"))
                self.assertEqual(fake_latest.get("version"), "2026092802.02504079.mocked")

        # Post-condition: strictly assert real site/latest.json was NOT modified
        real_bytes_after = real_latest_file.read_bytes()
        self.assertEqual(real_bytes_before, real_bytes_after, "P0 Violation: real site/latest.json was modified by test!")

    def test_activate_release_deployment_failure_fails_and_does_not_modify_manifest(self):
        from scripts.publish_cloudflare import create_updater_zip

        real_latest_file = ROOT / "site/latest.json"
        real_bytes_before = real_latest_file.read_bytes()

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            fake_root = base / "fake_repo"
            fake_site = fake_root / "site"
            fake_site.mkdir(parents=True)
            (fake_site / "index.html").write_text("<html>mock</html>", encoding="utf-8")
            (fake_site / "_headers").write_text("/*\n  X-Frame-Options: DENY", encoding="utf-8")
            (fake_site / "latest.json").write_text(json.dumps({"version": "2026092802.02504079.e86b8c53"}), encoding="utf-8")

            run_dir = base / "test_run"
            public_dir = run_dir / "build/public"
            public_dir.mkdir(parents=True)

            updater_path = base / "temp_up.zip"
            up_sha, up_size = create_updater_zip(updater_path)
            prefix = up_sha[:12]
            shutil.copy2(updater_path, public_dir / f"LimbusUpdater-{prefix}.zip")

            manifest = {
                "schema_version": 1,
                "version": "2026092802.02504079.failmock",
                "source": {"raw_version": "windows-sha256:02504079", "chinese_release": "2026092802"},
                "package": {
                    "url": "https://limbus-cdn.deadfish.win/releases/v1/pkg.zip",
                    "sha256": "b" * 64,
                    "size": 600,
                },
                "updater": {
                    "url": "https://limbus-cdn.deadfish.win/updater/up.zip",
                    "sha256": up_sha,
                    "size": up_size,
                },
                "notes": "mocked fail test",
            }
            receipt = {
                "lang_zip": {
                    "url": manifest["package"]["url"],
                    "sha256": manifest["package"]["sha256"],
                    "bytes": manifest["package"]["size"],
                },
                "updater_zip": {
                    "url": manifest["updater"]["url"],
                    "sha256": up_sha,
                    "bytes": up_size,
                },
            }

            (public_dir / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
            (public_dir / "upload-receipt.json").write_text(json.dumps(receipt), encoding="utf-8")

            # Mock verify_remote_url to pass, but deploy_static_site to fail
            with patch("scripts.activate_release.ROOT", fake_root), \
                 patch("scripts.activate_release.verify_remote_url"), \
                 patch("scripts.deploy_static_site.deploy_static_site", return_value=False):

                from scripts.activate_release import main
                with patch("sys.argv", ["scripts/activate_release.py", "--run-dir", str(run_dir)]):
                    with self.assertRaises(SystemExit) as cm:
                        main()
                    self.assertEqual(cm.exception.code, 1)

            fake_site_latest = json.loads((fake_site / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(fake_site_latest.get("version"), "2026092802.02504079.e86b8c53")

        real_bytes_after = real_latest_file.read_bytes()
        self.assertEqual(real_bytes_before, real_bytes_after, "real site/latest.json was modified on failure!")

    def test_activate_release_failure_does_not_modify_local_manifest(self):
        from scripts.publish_cloudflare import create_updater_zip

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            run_dir = base / "test_run"
            public_dir = run_dir / "build/public"
            public_dir.mkdir(parents=True)

            updater_path = base / "temp_up.zip"
            up_sha, up_size = create_updater_zip(updater_path)
            prefix = up_sha[:12]
            shutil.copy2(updater_path, public_dir / f"LimbusUpdater-{prefix}.zip")

            fake_manifest = {
                "schema_version": 1,
                "version": "v999.000",
                "source": {"raw_version": "test", "chinese_release": "999"},
                "package": {
                    "url": "https://limbus-cdn.deadfish.win/releases/v999/LimbusTranslation.zip",
                    "sha256": "0" * 64,
                    "size": 12345,
                },
                "updater": {
                    "url": "https://limbus-cdn.deadfish.win/updater/LimbusUpdater.zip",
                    "sha256": up_sha,
                    "size": up_size,
                },
                "notes": "fake",
            }
            fake_receipt = {
                "lang_zip": {
                    "url": fake_manifest["package"]["url"],
                    "sha256": fake_manifest["package"]["sha256"],
                    "bytes": fake_manifest["package"]["size"],
                },
                "updater_zip": {
                    "url": fake_manifest["updater"]["url"],
                    "sha256": up_sha,
                    "bytes": up_size,
                },
            }

            (public_dir / "latest.json").write_text(json.dumps(fake_manifest), encoding="utf-8")
            (public_dir / "upload-receipt.json").write_text(json.dumps(fake_receipt), encoding="utf-8")

            # Capture current site/latest.json
            site_latest_before = (ROOT / "site/latest.json").read_text(encoding="utf-8")

            # Running activate_release should fail remote package verify without touching site/latest.json
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts/activate_release.py"), "--run-dir", str(run_dir)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)

            site_latest_after = (ROOT / "site/latest.json").read_text(encoding="utf-8")
            self.assertEqual(site_latest_before, site_latest_after, "site/latest.json was modified on failure!")

    def test_activate_release_no_vps_commands(self):
        # Read activate_release.py source and confirm no SSH / SCP / VPS mentions
        code = (ROOT / "scripts/activate_release.py").read_text(encoding="utf-8")
        self.assertNotIn("VPS_HOST", code)
        self.assertNotIn("SSH_TARGET", code)
        self.assertNotIn("run_ssh", code)
        self.assertNotIn("run_scp_upload", code)
        self.assertNotIn("readlink", code)


if __name__ == "__main__":
    unittest.main()
