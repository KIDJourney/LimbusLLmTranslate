# LimbusLLmTranslate

面向 Windows 版《边狱公司》的中文补译工具。基于上游最新 LLC 中文包补译游戏新增韩文内容，通过游戏自带的自定义语言接口安装到 `LimbusCompany_Data\Lang\LLC_zh-CN`。

- [简化发布工作流](docs/release-workflow.md)
- [Windows 安装、回滚与来源](docs/windows-install.md)

## 核心脚本

- `scripts/windows_source.py`：提取 Windows 本地游戏 `Localize\kr` 快照（自动探测本机 Steam 游戏路径，也支持 `--host` SSH 提取）。
- `scripts/llc_snapshot.py`：拉取最新 LLC Release 中文包并校验 SHA-256、字体与上游授权协议。
- `scripts/localization.py`：字段级 diff、单条译文格式校验与完整语言树合并（Python 3.9+，仅标准库）。
- `scripts/translation_memory.py`：从当前 KR + LLC 快照构建术语与上下文参考索引。
- `scripts/translation_pipeline.py`：精简流水线入口，提供 `prepare`（快照+diff+分片）、`merge`（合并分片译文）和 `validate`（格式与完整性校验）。
- `scripts/package_translation.py`：校验后打包 `build/latest.zip`（版本格式 `<LLCtag>.<source_hash[:8]>.<translation_hash[:8]>`），保留空 `Font/Title` 目录、有效字体与 `LICENSE_UPSTREAM.txt`。
- `scripts/Install-LimbusTranslation.ps1` / `scripts/Update-LimbusTranslation.ps1`：Windows 安装与更新脚本（支持 `-WhatIf`、备份与回滚）。
- `scripts/publish_cloudflare.py` / `scripts/activate_release.py` / `scripts/check_publish.py`：按需发布到 Cloudflare R2 与官网。

## 使用流程（单轮翻译，简洁直出）

1. **准备快照与分片**（在 Windows 本机自动探测游戏目录；若线上已是最新返回退出码 `10`，加 `--force` 强制生成）：
   ```powershell
   python scripts/translation_pipeline.py prepare --run-dir .workflow-runs/latest
   ```
2. **翻译各分片**：
   参考每个分片目录下的 `input.json`、`glossary.json`、`context.json`（LLC 既有译名证据），将待译条目翻译一遍并写入对应分片的 `translations.json`。
3. **合并并校验**：
   ```powershell
   python scripts/translation_pipeline.py merge --run-dir .workflow-runs/latest
   python scripts/translation_pipeline.py validate --run-dir .workflow-runs/latest
   ```
4. **打包语言包**：
   ```powershell
   python scripts/package_translation.py --run-dir .workflow-runs/latest
   ```
   产物输出到 `build/latest.zip` 与 `<run_dir>/build/releases/<version>/LLC_zh-CN`。
5. **本地安装到游戏**（请先关闭游戏；可先加 `-WhatIf` 预演）：
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts/Install-LimbusTranslation.ps1 `
     -GamePath "D:\steam\steamapps\common\Limbus Company" `
     -PackagePath ".workflow-runs\latest\build\releases\<version>\LLC_zh-CN"
   ```

## 运行测试

```powershell
python -m unittest discover -s tests -v
```

## 许可说明

本项目代码保留原许可证；上游译文与字体的授权独立。分发包含上游内容的语言包时，须保留来源、署名及 `LICENSE_UPSTREAM.txt`（CC BY-NC-SA 4.0）。
