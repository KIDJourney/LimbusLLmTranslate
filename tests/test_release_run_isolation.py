"""Tests for release run isolation in activate_release and check_publish."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReleaseRunIsolationTests(unittest.TestCase):
    def test_activate_release_missing_run_dir_fails(self):
        """Must fail if neither --run-dir nor WORKFLOW_RUN_DIR is supplied (no fallback to root)."""
        env = {k: v for k, v in os.environ.items() if k != "WORKFLOW_RUN_DIR"}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/activate_release.py")],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Refusing to fallback to root", proc.stderr)

    def test_check_publish_missing_run_dir_fails(self):
        """Must fail if neither --run-dir nor WORKFLOW_RUN_DIR is supplied (no fallback to root)."""
        env = {k: v for k, v in os.environ.items() if k != "WORKFLOW_RUN_DIR"}
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts/check_publish.py")],
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("Refusing to fallback to root", proc.stderr)

    def test_cross_run_isolation_reads_correct_run(self):
        """Verify that when run_a and run_b exist, activate_release strictly reads run_b."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            run_a = base / "run_a"
            run_b = base / "run_b"

            (run_a / "build/public").mkdir(parents=True)
            (run_b / "build/public").mkdir(parents=True)

            latest_a = {
                "schema_version": 1,
                "version": "v1.0.0.a",
                "package": {"url": "https://limbus-cdn.deadfish.win/a.zip", "sha256": "sha_a", "size": 10},
                "updater": {"url": "https://limbus-cdn.deadfish.win/up_a.zip", "sha256": "0123456789012345", "size": 10},
            }
            latest_b = {
                "schema_version": 1,
                "version": "v1.0.0.b",
                "package": {"url": "https://limbus-cdn.deadfish.win/b.zip", "sha256": "sha_b", "size": 20},
                "updater": {"url": "https://limbus-cdn.deadfish.win/up_b.zip", "sha256": "9876543210987654", "size": 20},
            }

            (run_a / "build/public/latest.json").write_text(json.dumps(latest_a), encoding="utf-8")
            (run_b / "build/public/latest.json").write_text(json.dumps(latest_b), encoding="utf-8")

            receipt_b = {
                "lang_zip": {"url": "https://limbus-cdn.deadfish.win/b.zip", "sha256": "sha_b", "bytes": 20},
                "updater_zip": {"url": "https://limbus-cdn.deadfish.win/up_b.zip", "sha256": "9876543210987654", "bytes": 20},
            }
            (run_b / "build/public/upload-receipt.json").write_text(json.dumps(receipt_b), encoding="utf-8")

            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts/activate_release.py"), "--run-dir", str(run_b)],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("LimbusUpdater-987654321098.zip", proc.stderr + proc.stdout)


if __name__ == "__main__":
    unittest.main()
