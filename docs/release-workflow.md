# 简化翻译与发布工作流

项目已移除原先冗余的 `.dev-workflow` DAG 引擎、Herdr 窗格池调度与多轮独立复核流程，精简为 **4 步直出流水线**：

## 1. `prepare` — 抓取快照与生成分片

```powershell
python scripts/translation_pipeline.py prepare --run-dir .workflow-runs/<run_id>
```

- **KR 原文**：`scripts/windows_source.py` 在 Windows 上默认直接读取本机游戏目录（优先按 `Player.log` 与常见 Steam 路径自动探测，也可用 `--kr-path` 手动指定；非 Windows 环境默认通过 SSH 提取）。
- **LLC 中文基线**：`scripts/llc_snapshot.py` 拉取最新上游 LLC Release，校验 SHA-256、字体与 `LICENSE_UPSTREAM.txt`。
- **增量判断**：与线上 `https://limbus-cn.deadfish.win/latest.json` 比对；若 KR hash 与 LLC 版本均未变则退出码 `10`（传入 `--force` 可跳过）。
- **分片与参考记忆**：运行 `localization.py diff`，构建 `translation_memory.json`，按文件和字符预算输出独立分片（`input.json`、`glossary.json`、`context.json`、`prompt.txt`）。

## 2. 单轮翻译

对 `shards/shard_XX/` 中的待译条目结合 `glossary.json` 与 `context.json` 翻译一遍，输出 `<shard_dir>/translations.json`（保留 `file`、`path`、`source`，新增非空 `translation`）。

## 3. `merge` & `validate` — 合并与严格格式校验

```powershell
python scripts/translation_pipeline.py merge --run-dir .workflow-runs/<run_id>
python scripts/translation_pipeline.py validate --run-dir .workflow-runs/<run_id>
```

- 校验所有分片覆盖完整、无遗漏无重复、无原文篡改。
- 对每条译文执行 `localization.validate_translation`：禁止空串、禁止韩文残留、严格保留富文本标签 / `{0}` 占位符 / `[Token]` / 换行符数量。
- 通过后生成 `validation_passed.json`（无需额外的独立复核轮次或 `review.json`）。

## 4. `package` — 打包与安装 / 发布

```powershell
python scripts/package_translation.py --run-dir .workflow-runs/<run_id>
```

- 动态版本号：`<LLCtag>.<source_hash[:8]>.<translation_hash[:8]>`。
- 输出 `build/latest.zip` 与 `<run_dir>/build/releases/<version>/LLC_zh-CN`（包含 `Font/Context` 字体、空 `Font/Title` 目录、`LICENSE_UPSTREAM.txt`、`NOTICE.txt`）。
- 本地安装使用 `scripts/Install-LimbusTranslation.ps1`；线上发布按需依次执行 `publish_cloudflare.py`、`activate_release.py`、`check_publish.py`。
