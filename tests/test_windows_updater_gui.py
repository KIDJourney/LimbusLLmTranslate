import unittest
import zipfile
import tempfile
from pathlib import Path
import os
import shutil

ROOT = Path(__file__).resolve().parent.parent

class TestWindowsUpdaterGui(unittest.TestCase):
    def test_updater_files_exist_and_bom(self):
        # Update-LimbusTranslation.ps1 and LimbusUpdater.GUI.ps1 contain Chinese characters and must have BOM for PS 5.1
        ps1_files_with_chinese = [
            ROOT / "scripts/Update-LimbusTranslation.ps1",
            ROOT / "scripts/LimbusUpdater.GUI.ps1"
        ]
        for f in ps1_files_with_chinese:
            self.assertTrue(f.is_file(), f"{f.name} must exist")
            raw = f.read_bytes()
            self.assertTrue(raw.startswith(b"\xef\xbb\xbf"), f"{f.name} must start with UTF-8 BOM")
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf\xef\xbb\xbf"), f"{f.name} has double BOM!")

        self.assertTrue((ROOT / "scripts/Install-LimbusTranslation.ps1").is_file())
        self.assertTrue((ROOT / "scripts/LimbusUpdater.vbs").is_file())
        self.assertTrue((ROOT / "scripts/Update-LimbusTranslation.bat").is_file())

    def test_create_updater_zip_single_bom_and_contents(self):
        from scripts.publish_cloudflare import create_updater_zip
        temp_dir = tempfile.mkdtemp()
        try:
            zip_dest = Path(temp_dir) / "updater.zip"
            sha, size = create_updater_zip(zip_dest)
            self.assertTrue(zip_dest.is_file())

            with zipfile.ZipFile(zip_dest, "r") as zf:
                namelist = zf.namelist()
                for req in [
                    "Update-LimbusTranslation.bat",
                    "LimbusUpdater.vbs",
                    "LimbusUpdater.GUI.ps1",
                    "Update-LimbusTranslation.ps1",
                    "Install-LimbusTranslation.ps1",
                    "README_Updater.md"
                ]:
                    self.assertIn(req, namelist)

                # Check BOM in zip for ps1 (packaged with single BOM)
                for ps1 in ["Update-LimbusTranslation.ps1", "LimbusUpdater.GUI.ps1", "Install-LimbusTranslation.ps1"]:
                    content = zf.read(ps1)
                    self.assertTrue(content.startswith(b"\xef\xbb\xbf"), f"{ps1} in zip must have BOM")
                    self.assertFalse(content.startswith(b"\xef\xbb\xbf\xef\xbb\xbf"), f"{ps1} in zip has double BOM!")
        finally:
            shutil.rmtree(temp_dir)

    def test_activate_release_updater_verification(self):
        from scripts.activate_release import verify_updater_zip
        from scripts.publish_cloudflare import create_updater_zip
        temp_dir = tempfile.mkdtemp()
        try:
            zip_dest = Path(temp_dir) / "updater.zip"
            sha, size = create_updater_zip(zip_dest)
            verify_updater_zip(zip_dest, sha, size)
        finally:
            shutil.rmtree(temp_dir)

if __name__ == "__main__":
    unittest.main()
