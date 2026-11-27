#!/usr/bin/env python3
"""Tests for the simplified single-pass translation pipeline, packaging, and pre-publish validation."""

from __future__ import annotations

import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import package_translation as pt
import publish_cloudflare as pc
import translation_pipeline as tp


class TestTranslationPipeline(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temp_dir.name)
        self.run_dir = self.workspace / "test_run"
        self.run_dir.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        self.temp_dir.cleanup()

    def _setup_mock_snapshots(
        self,
        run_dir: Path,
        raw_ver: str = "windows-sha256:1122334455667788",
        source_hash: str = "1122334455667788",
        llc_ver: str = "2026111901",
        include_license: bool = True,
        include_fonts: bool = True,
    ) -> tuple[Path, Path]:
        source_dir = run_dir / "snapshot/source"
        llc_dir = run_dir / "snapshot/llc"
        source_dir.mkdir(parents=True, exist_ok=True)
        llc_dir.mkdir(parents=True, exist_ok=True)

        (source_dir / "provenance.json").write_text(
            json.dumps({"source_kind": "windows_local", "raw_version": raw_ver, "source_hash": source_hash}),
            encoding="utf-8",
        )
        (llc_dir / "provenance.json").write_text(
            json.dumps({"release": llc_ver, "asset_sha256": "aabbccdd"}),
            encoding="utf-8",
        )
        if include_license:
            (llc_dir / "LICENSE_UPSTREAM.txt").write_text("CC-BY-NC-SA-4.0 upstream license text\n", encoding="utf-8")

        kr_dir = source_dir / "KR"
        cn_dir = llc_dir / "LLC_zh-CN"
        kr_dir.mkdir(parents=True, exist_ok=True)
        cn_dir.mkdir(parents=True, exist_ok=True)

        if include_fonts:
            font_dir = cn_dir / "Font"
            (font_dir / "Context").mkdir(parents=True, exist_ok=True)
            (font_dir / "Title").mkdir(parents=True, exist_ok=True)
            (font_dir / "Context" / "Pretendard-Regular.otf").write_bytes(b"mock font binary data")

        dummy_kr = {"data": [{"id": 1, "name": "테스트", "desc": "안녕"}]}
        dummy_cn = {"data": [{"id": 1, "name": "测试"}]}
        (kr_dir / "test.json").write_text(json.dumps(dummy_kr), encoding="utf-8")
        (cn_dir / "test.json").write_text(json.dumps(dummy_cn), encoding="utf-8")
        return source_dir, llc_dir

    def test_prepare_up_to_date_exit_10(self):
        self._setup_mock_snapshots(self.run_dir, raw_ver="windows-sha256:11223344", source_hash="11223344", llc_ver="2026111901")
        mock_online = {
            "schema_version": 1,
            "version": "2026111901.11223344.aabbccdd",
            "source": {"raw_version": "windows-sha256:11223344", "chinese_release": "2026111901"},
        }
        with patch.object(tp, "run_snapshot_clis") as mock_clis, patch.object(tp, "get_live_published_manifest", return_value=mock_online):
            mock_clis.return_value = (
                {"source_kind": "windows_local", "raw_version": "windows-sha256:11223344", "source_hash": "11223344"},
                {"release": "2026111901", "asset_sha256": "aabbccdd"},
            )
            self.assertEqual(tp.prepare(self.run_dir), 10)
            self.assertEqual(json.loads((self.run_dir / "status.json").read_text())["status"], "up_to_date")

    def test_prepare_merge_validate_package_single_pass(self):
        """Full single-pass flow: prepare -> translate shard -> merge -> validate -> package (no review.json)."""
        self._setup_mock_snapshots(self.run_dir, raw_ver="windows-sha256:99999999", source_hash="99999999", llc_ver="2026111901")
        with patch.object(tp, "run_snapshot_clis") as mock_clis, patch.object(tp, "get_live_published_manifest", return_value=None):
            mock_clis.return_value = (
                {"source_kind": "windows_local", "raw_version": "windows-sha256:99999999", "source_hash": "99999999"},
                {"release": "2026111901", "asset_sha256": "aabbccdd"},
            )
            self.assertEqual(tp.prepare(self.run_dir), 0)

        shard_dir = self.run_dir / "shards/shard_00"
        inp = json.loads((shard_dir / "input.json").read_text(encoding="utf-8"))
        self.assertEqual(len(inp), 1)
        out = [{**inp[0], "translation": "你好"}]
        (shard_dir / "translations.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

        self.assertEqual(tp.merge(self.run_dir), 0)
        self.assertEqual(tp.validate(self.run_dir), 0)
        self.assertTrue((self.run_dir / "validation_passed.json").is_file())
        self.assertFalse((self.run_dir / "review.json").exists())

        self.assertEqual(pt.package_release(self.run_dir), 0)
        meta = json.loads((self.run_dir / "build/latest.json").read_text(encoding="utf-8"))
        trans_sha = tp.file_sha256(self.run_dir / "translations.json")
        self.assertEqual(meta["version"], f"2026111901.99999999.{trans_sha[:8]}")

        with zipfile.ZipFile(self.run_dir / "build/latest.zip", "r") as zf:
            nl = zf.namelist()
            self.assertIn("LICENSE_UPSTREAM.txt", nl)
            self.assertIn("NOTICE.txt", nl)
            self.assertTrue(any("Font/Title" in n for n in nl))
            self.assertTrue(any("Font/Context" in n for n in nl))

    def test_validate_blocks_tampering_and_bad_format(self):
        diff_data = {
            "source": "/mock/kr",
            "chinese": "/mock/cn",
            "summary": {"pending_fields": 2, "review_fields": 0, "parse_errors": 0},
            "pending": [
                {"file": "test.json", "path": ["data", 0, "name"], "source": "테스트1", "current": None},
                {"file": "test.json", "path": ["data", 0, "desc"], "source": "안녕 {0}", "current": None},
            ],
            "review": [],
            "errors": [],
        }
        diff_file = self.run_dir / "diff.json"
        diff_file.write_text(json.dumps(diff_data, ensure_ascii=False), encoding="utf-8")

        shard_dir = self.run_dir / "shards/shard_00"
        shard_dir.mkdir(parents=True)
        shard_input = shard_dir / "input.json"
        shard_input.write_text(json.dumps(diff_data["pending"], ensure_ascii=False), encoding="utf-8")
        (self.run_dir / "shards_manifest.json").write_text(
            json.dumps({
                "diff_hash": tp.file_sha256(diff_file),
                "shards": [{"shard_id": "shard_00", "directory": str(shard_dir), "items_count": 2, "input_hash": tp.file_sha256(shard_input)}],
            }),
            encoding="utf-8",
        )

        good = [
            {"file": "test.json", "path": ["data", 0, "name"], "source": "테스트1", "translation": "测试1"},
            {"file": "test.json", "path": ["data", 0, "desc"], "source": "안녕 {0}", "translation": "你好 {0}"},
        ]
        trans_file = self.run_dir / "translations.json"
        trans_file.write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(tp.validate(self.run_dir), 0)

        # Source tampering fails
        bad_src = copy.deepcopy(good)
        bad_src[0]["source"] = "篡改"
        trans_file.write_text(json.dumps(bad_src, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(tp.validate(self.run_dir), 2)

        # Missing placeholder fails
        bad_fmt = copy.deepcopy(good)
        bad_fmt[1]["translation"] = "你好"
        trans_file.write_text(json.dumps(bad_fmt, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(tp.validate(self.run_dir), 2)

        # Hangul remaining fails
        bad_kr = copy.deepcopy(good)
        bad_kr[0]["translation"] = "테스트1"
        trans_file.write_text(json.dumps(bad_kr, ensure_ascii=False), encoding="utf-8")
        self.assertEqual(tp.validate(self.run_dir), 2)

    def test_package_fails_if_license_missing(self):
        self._setup_mock_snapshots(self.run_dir, include_license=False)
        diff_file = self.run_dir / "diff.json"
        diff_file.write_text(json.dumps({"pending": [], "review": [], "errors": []}), encoding="utf-8")
        (self.run_dir / "translations.json").write_text("[]", encoding="utf-8")
        (self.run_dir / "shards_manifest.json").write_text(json.dumps({"diff_hash": tp.file_sha256(diff_file), "shards": []}), encoding="utf-8")
        self.assertEqual(pt.package_release(self.run_dir), 2)

    def test_publish_strict_pre_publish_validation_failure(self):
        self._setup_mock_snapshots(self.run_dir, raw_ver="windows-sha256:11223344", source_hash="11223344", llc_ver="2026111901")
        orig_get_token = pc.get_token

        def fail_if_token_called():
            raise AssertionError("get_token() must NOT be called if validation fails!")

        pc.get_token = fail_if_token_called
        try:
            diff_data = {
                "source": str(self.run_dir / "snapshot/source/KR"),
                "chinese": str(self.run_dir / "snapshot/llc/LLC_zh-CN"),
                "summary": {"pending_fields": 1, "review_fields": 0, "parse_errors": 0},
                "pending": [{"file": "test.json", "path": ["data", 0, "desc"], "source": "안녕", "current": None}],
                "review": [],
                "errors": [],
            }
            diff_file = self.run_dir / "diff.json"
            diff_file.write_text(json.dumps(diff_data), encoding="utf-8")
            translations = [{"file": "test.json", "path": ["data", 0, "desc"], "source": "안녕", "translation": "你好"}]
            (self.run_dir / "translations.json").write_text(json.dumps(translations), encoding="utf-8")

            s_dir = self.run_dir / "shards/shard_00"
            s_dir.mkdir(parents=True)
            (s_dir / "input.json").write_text(json.dumps(diff_data["pending"]), encoding="utf-8")
            (self.run_dir / "shards_manifest.json").write_text(
                json.dumps({"diff_hash": tp.file_sha256(diff_file), "shards": [{"shard_id": "shard_00", "directory": str(s_dir), "input_hash": tp.file_sha256(s_dir / "input.json"), "items_count": 1}]}),
                encoding="utf-8",
            )

            # Missing build/latest.json fails before get_token
            self.assertEqual(pc.publish(self.run_dir), 2)

            self.assertEqual(tp.validate(self.run_dir), 0)
            self.assertEqual(pt.package_release(self.run_dir), 0)

            # Tampered translations.json fails publish
            orig_trans = (self.run_dir / "translations.json").read_text(encoding="utf-8")
            (self.run_dir / "translations.json").write_text("[]", encoding="utf-8")
            self.assertEqual(pc.publish(self.run_dir), 2)
            (self.run_dir / "translations.json").write_text(orig_trans, encoding="utf-8")

            # Tampered provenance fails publish
            prov_file = self.run_dir / "snapshot/source/provenance.json"
            orig_prov = prov_file.read_text(encoding="utf-8")
            prov_file.write_text(json.dumps({"source_kind": "windows_local", "raw_version": "tampered", "source_hash": "tampered"}), encoding="utf-8")
            self.assertEqual(pc.publish(self.run_dir), 2)
            prov_file.write_text(orig_prov, encoding="utf-8")
        finally:
            pc.get_token = orig_get_token

    def test_legacy_cli_migration_error(self):
        res_pkg = subprocess.run([sys.executable, str(ROOT / "scripts/package_translation.py")], capture_output=True, text=True)
        self.assertEqual(res_pkg.returncode, 2)
        res_pub = subprocess.run([sys.executable, str(ROOT / "scripts/publish_cloudflare.py")], capture_output=True, text=True)
        self.assertEqual(res_pub.returncode, 2)


if __name__ == "__main__":
    unittest.main()
