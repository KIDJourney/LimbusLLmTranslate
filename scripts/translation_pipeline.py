#!/usr/bin/env python3
"""Simplified translation pipeline: prepare, merge, and validate.

Workflow:
1. `prepare`: Capture local Windows KR snapshot (or SSH on non-Windows) + latest LLC Chinese release,
   compute diff, build LLC translation memory index, and partition pending entries into shards.
2. Translate each shard once -> `<shard_dir>/translations.json`.
3. `merge`: Merge all shard `translations.json` into `<run_dir>/translations.json`.
4. `validate`: Verify diff, shards, and translations integrity (tags, placeholders, newlines, no Hangul)
   and write `validation_passed.json` ready for packaging.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import localization
import translation_memory as tm

USER_AGENT = "LimbusTranslationUpdater/1.0"
LIVE_LATEST_URL = "https://limbus-cn.deadfish.win/latest.json"
VALID_SOURCE_KINDS = {"windows_local", "windows_ssh"}


def file_sha256(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            h.update(chunk)
    return h.hexdigest()


def safe_read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_file = path.with_suffix(path.suffix + ".tmp")
    temp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp_file, path)


def resolve_translations_file(run_dir: Path) -> Path:
    """Return the active translations artifact: reviewed-translations.json if present, else translations.json."""
    reviewed = run_dir / "reviewed-translations.json"
    if reviewed.is_file():
        return reviewed
    return run_dir / "translations.json"


def get_live_published_manifest(url: str = LIVE_LATEST_URL) -> dict[str, Any] | None:
    """Fetch live published manifest. HTTP 404 returns None; other errors abort with exit code 2."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status != 200:
                print(f"Error: Unexpected status code {resp.status} fetching {url}", file=sys.stderr)
                sys.exit(2)
            manifest = json.loads(resp.read().decode("utf-8"))
            if not isinstance(manifest, dict) or manifest.get("schema_version") != 1 or not isinstance(manifest.get("source"), dict):
                print(f"Error: Invalid live manifest schema at {url}", file=sys.stderr)
                sys.exit(2)
            return manifest
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        print(f"Error: HTTP {e.code} fetching live manifest {url}: {e}", file=sys.stderr)
        sys.exit(2)
    except Exception as e:
        print(f"Error: Network or parse error fetching live manifest {url}: {e}", file=sys.stderr)
        sys.exit(2)


def run_snapshot_clis(
    run_dir: Path,
    python_bin: str = sys.executable,
    kr_path: str | None = None,
    ssh_host: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    snapshot_dir = run_dir / "snapshot"
    source_dir = snapshot_dir / "source"
    llc_dir = snapshot_dir / "llc"

    # 1. windows_source.py
    cmd_source = [python_bin, str(ROOT / "scripts/windows_source.py"), "--output", str(source_dir)]
    if kr_path:
        cmd_source.extend(["--remote-path", kr_path])
    if ssh_host:
        cmd_source.extend(["--host", ssh_host])
    print(f"Executing: {' '.join(cmd_source)}")
    res_source = subprocess.run(cmd_source, capture_output=True, text=True)
    if res_source.returncode != 0:
        print(f"windows_source.py failed (exit {res_source.returncode}):\n{res_source.stderr}", file=sys.stderr)
        sys.exit(2)

    source_prov_file = source_dir / "provenance.json"
    if not source_prov_file.is_file():
        print(f"Missing {source_prov_file} after windows_source.py", file=sys.stderr)
        sys.exit(2)
    source_prov = safe_read_json(source_prov_file)

    # 2. llc_snapshot.py
    cmd_llc = [python_bin, str(ROOT / "scripts/llc_snapshot.py"), "--output", str(llc_dir)]
    print(f"Executing: {' '.join(cmd_llc)}")
    res_llc = subprocess.run(cmd_llc, capture_output=True, text=True)
    if res_llc.returncode != 0:
        print(f"llc_snapshot.py failed (exit {res_llc.returncode}):\n{res_llc.stderr}", file=sys.stderr)
        sys.exit(2)

    llc_prov_file = llc_dir / "provenance.json"
    if not llc_prov_file.is_file():
        print(f"Missing {llc_prov_file} after llc_snapshot.py", file=sys.stderr)
        sys.exit(2)
    llc_prov = safe_read_json(llc_prov_file)

    if source_prov.get("source_kind") not in VALID_SOURCE_KINDS:
        print(f"Error: Invalid source_kind in source provenance: {source_prov.get('source_kind')}", file=sys.stderr)
        sys.exit(2)
    if not source_prov.get("raw_version") or not source_prov.get("source_hash"):
        print("Error: Missing raw_version or source_hash in source provenance", file=sys.stderr)
        sys.exit(2)
    if not llc_prov.get("release"):
        print("Error: Missing release in llc provenance", file=sys.stderr)
        sys.exit(2)

    return source_prov, llc_prov


def versions_match_online(source_prov: dict[str, Any], llc_prov: dict[str, Any], online_manifest: dict[str, Any]) -> bool:
    if not online_manifest or not isinstance(online_manifest.get("source"), dict):
        return False

    source_info = online_manifest["source"]
    online_raw = source_info.get("raw_version")
    online_chinese = source_info.get("chinese_release")
    curr_chinese = llc_prov.get("release")
    curr_raw = source_prov.get("raw_version")
    source_hash = source_prov.get("source_hash")

    if not online_raw or not online_chinese or not curr_chinese or not curr_raw:
        return False

    raw_matches = (online_raw == curr_raw) or (bool(source_hash) and online_raw == f"windows-sha256:{source_hash}")
    return bool(raw_matches and online_chinese == curr_chinese)


def shard_pending_items(pending: list[dict[str, Any]], max_chars: int = 20000) -> list[list[dict[str, Any]]]:
    """Shard items preserving full file groups where possible while respecting max_chars."""
    file_groups: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for item in pending:
        file_groups[item["file"]].append(item)

    shards: list[list[dict[str, Any]]] = []
    current_shard: list[dict[str, Any]] = []
    current_chars = 0

    for items in file_groups.values():
        group_chars = sum(len(it.get("source", "")) for it in items)
        if current_shard and (current_chars + group_chars > max_chars):
            shards.append(current_shard)
            current_shard = []
            current_chars = 0

        if group_chars > max_chars:
            for item in items:
                item_len = len(item.get("source", ""))
                if current_shard and (current_chars + item_len > max_chars):
                    shards.append(current_shard)
                    current_shard = []
                    current_chars = 0
                current_shard.append(item)
                current_chars += item_len
        else:
            current_shard.extend(items)
            current_chars += group_chars

    if current_shard:
        shards.append(current_shard)

    return shards


def subshard_by_budget(
    shard_items: list[dict[str, Any]],
    context_cache: dict[int, Any],
    max_items: int = 50,
    max_budget: int = 40000,
) -> list[list[dict[str, Any]]]:
    """Sub-shard items ensuring max items <= max_items and combined JSON size <= max_budget chars."""
    if not shard_items:
        return []

    subshards: list[list[dict[str, Any]]] = []
    current_sub: list[dict[str, Any]] = []
    current_chars = 0

    for item in shard_items:
        ctx = context_cache.get(id(item))
        item_chars = len(json.dumps(item, ensure_ascii=False)) + len(json.dumps(ctx, ensure_ascii=False))
        if item_chars > max_budget:
            raise ValueError(
                f"Single item exceeds character budget {max_budget}: {item_chars} chars "
                f"(file={item.get('file')!r}, path={item.get('path')!r})"
            )
        if current_sub and (len(current_sub) >= max_items or current_chars + item_chars > max_budget):
            subshards.append(current_sub)
            current_sub = []
            current_chars = 0
        current_sub.append(item)
        current_chars += item_chars

    if current_sub:
        subshards.append(current_sub)

    return subshards


def prepare(
    run_dir: Path,
    python_bin: str = sys.executable,
    shard_max_chars: int = 20000,
    kr_path: str | None = None,
    ssh_host: str | None = None,
    force: bool = False,
) -> int:
    run_dir.mkdir(parents=True, exist_ok=True)
    source_prov, llc_prov = run_snapshot_clis(run_dir, python_bin, kr_path=kr_path, ssh_host=ssh_host)

    if not force:
        online_manifest = get_live_published_manifest()
        if online_manifest is not None and versions_match_online(source_prov, llc_prov, online_manifest):
            print(f"Live published version matches current source & LLC snapshot ({online_manifest.get('version')}).")
            safe_write_json(
                run_dir / "status.json",
                {
                    "status": "up_to_date",
                    "raw_version": source_prov.get("raw_version"),
                    "chinese_release": llc_prov.get("release"),
                    "online_version": online_manifest.get("version"),
                },
            )
            print("Exit 10: No update needed.")
            return 10

    source_kr = run_dir / "snapshot/source/KR"
    llc_cn = run_dir / "snapshot/llc/LLC_zh-CN"
    diff_file = run_dir / "diff.json"

    print("Running localization diff...")
    localization.diff(
        argparse.Namespace(
            source=str(source_kr),
            chinese=str(llc_cn),
            previous_source=None,
            output=str(diff_file),
        )
    )

    if not diff_file.is_file():
        print(f"Diff output missing at {diff_file}", file=sys.stderr)
        return 2

    diff_data = safe_read_json(diff_file)
    summary = diff_data.get("summary", {})
    if summary.get("parse_errors", 0) > 0 or diff_data.get("errors"):
        print(f"Diff failed with {summary.get('parse_errors')} parse errors: {diff_data.get('errors')}", file=sys.stderr)
        return 2

    pending = diff_data.get("pending", [])
    review = diff_data.get("review", [])

    tm_index = tm.build_translation_memory_index(source_kr, llc_cn, pending, review)
    tm_file = run_dir / "translation_memory.json"
    safe_write_json(tm_file, tm_index)
    index_hash = file_sha256(tm_file)

    context_cache = {
        id(it): tm.query_item_evidence(tm_index, it.get("file", ""), it.get("path", []), it.get("source", ""))
        for it in pending
    }

    raw_shards = shard_pending_items(pending, max_chars=shard_max_chars)
    shards_list = []
    for raw_items in raw_shards:
        shards_list.extend(subshard_by_budget(raw_items, context_cache, max_items=50, max_budget=40000))

    shards_dir = run_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)

    glossary_path = ROOT / "database/keywords_static.json"
    glossary_db = safe_read_json(glossary_path) if glossary_path.is_file() else {}

    manifest_shards = []
    for idx, shard_items in enumerate(shards_list):
        shard_id = f"shard_{idx:02d}"
        s_dir = shards_dir / shard_id
        s_dir.mkdir(parents=True, exist_ok=True)

        input_path = s_dir / "input.json"
        safe_write_json(input_path, shard_items)

        shard_sources = [item.get("source", "") for item in shard_items]
        shard_glossary = {k: v for k, v in glossary_db.items() if k and any(k in s for s in shard_sources)}
        safe_write_json(s_dir / "glossary.json", shard_glossary)

        shard_context = [context_cache[id(it)] for it in shard_items]
        context_path = s_dir / "context.json"
        safe_write_json(context_path, shard_context)
        context_hash = file_sha256(context_path)

        prompt_text = (
            f"工作目录：{s_dir.resolve()}\n"
            f"输入文件：{input_path.resolve()}\n"
            f"参考词表与记忆：{(s_dir / 'glossary.json').resolve()}、{context_path.resolve()}\n"
            f"输出文件：{(s_dir / 'translations.json').resolve()}\n\n"
            "要求：\n"
            "1. 将 input.json 中每条韩文 source 翻译为自然准确的简体中文，遵循 LLC 既有译名与语境。\n"
            "2. 完整保留每条的 file、path、source，新增非空 translation 字符串；项数与顺序必须与 input.json 完全一致。\n"
            "3. 保留所有富文本标签（如 <color=...>, </color>）、{0} 占位符、[Token] 和换行符数量，不得残留韩文。\n"
            "4. 不要修改输入文件或快照文件。\n"
        )
        (s_dir / "prompt.txt").write_text(prompt_text, encoding="utf-8")

        manifest_shards.append(
            {
                "shard_id": shard_id,
                "directory": str(s_dir),
                "items_count": len(shard_items),
                "input_hash": file_sha256(input_path),
                "context_hash": context_hash,
                "index_hash": index_hash,
                "index_file": "translation_memory.json",
            }
        )

    safe_write_json(
        run_dir / "shards_manifest.json",
        {
            "diff_hash": file_sha256(diff_file),
            "total_pending": len(pending),
            "total_review": len(review),
            "shards_count": len(manifest_shards),
            "shards": manifest_shards,
            "translation_memory_hash": index_hash,
            "translation_memory_file": "translation_memory.json",
            "raw_version": source_prov.get("raw_version"),
            "source_hash": source_prov.get("source_hash"),
            "llc_release": llc_prov.get("release"),
        },
    )
    safe_write_json(run_dir / "review_items.json", review)

    print(f"Preparation complete: {len(pending)} pending items in {len(manifest_shards)} shards ({len(review)} skipped review/dummy items).")
    return 0


def merge(run_dir: Path) -> int:
    """Merge all shard translations.json files into run_dir/translations.json in exact diff order."""
    diff_file = run_dir / "diff.json"
    manifest_file = run_dir / "shards_manifest.json"
    if not diff_file.is_file() or not manifest_file.is_file():
        print("Error: Missing diff.json or shards_manifest.json", file=sys.stderr)
        return 2

    diff_data = safe_read_json(diff_file)
    shards_manifest = safe_read_json(manifest_file)
    pending_items = diff_data.get("pending", [])

    shard_map: dict[tuple[str, str], dict[str, Any]] = {}
    for s_info in shards_manifest.get("shards", []):
        s_dir = Path(s_info["directory"])
        inp_file = s_dir / "input.json"
        tr_file = s_dir / "translations.json"
        if not tr_file.is_file():
            print(f"Error: Missing shard translation output: {tr_file}", file=sys.stderr)
            return 2

        inp_items = safe_read_json(inp_file)
        tr_items = safe_read_json(tr_file)
        if not isinstance(tr_items, list) or len(tr_items) != len(inp_items):
            print(f"Error: {s_info.get('shard_id')} count mismatch ({len(tr_items) if isinstance(tr_items, list) else 'non-list'} != {len(inp_items)})", file=sys.stderr)
            return 2

        for exp, got in zip(inp_items, tr_items):
            if not isinstance(got, dict) or got.get("file") != exp.get("file") or got.get("path") != exp.get("path") or got.get("source") != exp.get("source"):
                print(f"Error: {s_info.get('shard_id')} item mismatch on {exp.get('file')}:{exp.get('path')}", file=sys.stderr)
                return 2
            try:
                localization.validate_translation(exp["source"], got.get("translation"))
            except Exception as exc:
                print(f"Error: Invalid translation in {s_info.get('shard_id')} ({exp.get('file')}): {exc}", file=sys.stderr)
                return 2
            key = (exp["file"], json.dumps(exp["path"], sort_keys=True))
            shard_map[key] = {
                "file": exp["file"],
                "path": exp["path"],
                "source": exp["source"],
                "translation": got["translation"],
            }

    merged = []
    for p in pending_items:
        key = (p["file"], json.dumps(p["path"], sort_keys=True))
        if key not in shard_map:
            print(f"Error: Missing merged translation for {key}", file=sys.stderr)
            return 2
        merged.append(shard_map[key])

    out_file = run_dir / "translations.json"
    safe_write_json(out_file, merged)
    print(f"Merged {len(merged)} translations into {out_file}")
    return 0


def validate(run_dir: Path) -> int:
    """Validate diff, shard coverage, and translations (single-pass; no separate review stage required)."""
    diff_file = run_dir / "diff.json"
    if not diff_file.is_file():
        print(f"Error: {diff_file} not found", file=sys.stderr)
        return 2

    diff_data = safe_read_json(diff_file)
    summary = diff_data.get("summary", {})
    if summary.get("parse_errors", 0) > 0 or diff_data.get("errors"):
        print(f"Validation failed: diff contains parse errors: {summary.get('parse_errors')}", file=sys.stderr)
        return 2

    pending_items = diff_data.get("pending", [])
    actual_diff_hash = file_sha256(diff_file)

    # 1. Validate shards manifest & coverage if present
    manifest_file = run_dir / "shards_manifest.json"
    if not manifest_file.is_file():
        print(f"Error: {manifest_file} not found", file=sys.stderr)
        return 2
    shards_manifest = safe_read_json(manifest_file)
    if shards_manifest.get("diff_hash") != actual_diff_hash:
        print("Validation failed: shards_manifest diff_hash mismatch", file=sys.stderr)
        return 2

    all_shard_items = []
    for s_info in shards_manifest.get("shards", []):
        s_input = Path(s_info["directory"]) / "input.json"
        if not s_input.is_file():
            print(f"Validation failed: shard input missing {s_input}", file=sys.stderr)
            return 2
        if file_sha256(s_input) != s_info.get("input_hash"):
            print(f"Validation failed: shard {s_info.get('shard_id')} input hash mismatch", file=sys.stderr)
            return 2
        all_shard_items.extend(safe_read_json(s_input))

    if len(all_shard_items) != len(pending_items):
        print(f"Validation failed: total shard items {len(all_shard_items)} != pending {len(pending_items)}", file=sys.stderr)
        return 2

    pending_key_map = {}
    for p in pending_items:
        pkey = (p["file"], json.dumps(p["path"], sort_keys=True))
        if pkey in pending_key_map:
            print(f"Validation failed: duplicate key in diff pending: {pkey}", file=sys.stderr)
            return 2
        pending_key_map[pkey] = p

    shard_seen_keys = set()
    for s_item in all_shard_items:
        skey = (s_item["file"], json.dumps(s_item["path"], sort_keys=True))
        if skey not in pending_key_map or skey in shard_seen_keys:
            print(f"Validation failed: unknown or duplicate shard item {skey}", file=sys.stderr)
            return 2
        if s_item.get("source") != pending_key_map[skey].get("source"):
            print(f"Validation failed: shard source mismatch for {skey}", file=sys.stderr)
            return 2
        shard_seen_keys.add(skey)

    # 2. Validate translations file (reviewed-translations.json if present, else translations.json)
    trans_file = resolve_translations_file(run_dir)
    if not trans_file.is_file():
        print(f"Error: {trans_file} not found", file=sys.stderr)
        return 2

    translations = safe_read_json(trans_file)
    if not isinstance(translations, list) or len(translations) != len(pending_items):
        print(
            f"Validation failed: {trans_file.name} count {len(translations) if isinstance(translations, list) else 'non-list'} != pending {len(pending_items)}",
            file=sys.stderr,
        )
        return 2

    seen_keys = set()
    for item in translations:
        if not isinstance(item, dict):
            print(f"Invalid item in {trans_file.name}", file=sys.stderr)
            return 2
        key = (item.get("file"), json.dumps(item.get("path"), sort_keys=True))
        if key not in pending_key_map:
            print(f"Unknown item in {trans_file.name}: {key}", file=sys.stderr)
            return 2
        if key in seen_keys:
            print(f"Duplicate item in {trans_file.name}: {key}", file=sys.stderr)
            return 2
        seen_keys.add(key)

        expected_item = pending_key_map[key]
        if item.get("source") != expected_item.get("source"):
            print(f"Source tampering detected for {key}!", file=sys.stderr)
            return 2

        try:
            localization.validate_translation(expected_item["source"], item.get("translation"))
        except Exception as e:
            print(f"Invalid translation for {key}: {e}", file=sys.stderr)
            return 2

    actual_trans_hash = file_sha256(trans_file)
    validation_receipt = {
        "status": "passed",
        "pending_items_validated": len(translations),
        "diff_hash": actual_diff_hash,
        "translations_file": trans_file.name,
        "translations_hash": actual_trans_hash,
    }
    safe_write_json(run_dir / "validation_passed.json", validation_receipt)
    print(f"Validation passed: {len(translations)} translations verified ({trans_file.name}).")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Simplified Limbus Translation Pipeline")
    subparsers = parser.add_subparsers(dest="command", required=True)

    prepare_p = subparsers.add_parser("prepare", help="Capture snapshots, diff, and generate shards")
    prepare_p.add_argument("--run-dir", required=True, help="Run directory")
    prepare_p.add_argument("--shard-max-chars", type=int, default=20000, help="Max characters per shard")
    prepare_p.add_argument("--kr-path", default=None, help="Explicit Windows KR directory path (auto-discovered on Windows)")
    prepare_p.add_argument("--host", default=None, help="Optional SSH host (if capturing remotely)")
    prepare_p.add_argument("--force", action="store_true", help="Skip live version up-to-date check")

    merge_p = subparsers.add_parser("merge", help="Merge shard translations.json into run_dir/translations.json")
    merge_p.add_argument("--run-dir", required=True, help="Run directory")

    validate_p = subparsers.add_parser("validate", help="Validate shards and translations")
    validate_p.add_argument("--run-dir", required=True, help="Run directory")

    args = parser.parse_args()
    run_dir = Path(args.run_dir).resolve()

    if args.command == "prepare":
        sys.exit(prepare(run_dir, shard_max_chars=args.shard_max_chars, kr_path=args.kr_path, ssh_host=args.host, force=args.force))
    elif args.command == "merge":
        sys.exit(merge(run_dir))
    elif args.command == "validate":
        sys.exit(validate(run_dir))


if __name__ == "__main__":
    main()
