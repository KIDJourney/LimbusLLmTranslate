# 项目规则

- 产品面向 Windows 版《边狱公司》，Python 数据与构建工具保持标准库实现，命令见 `README.md`。
- 数据来源：
  - 韩文原文由 `scripts/windows_source.py` 直接读取本机 Windows 游戏目录（自动探测 Steam 安装路径下的 `LimbusCompany_Data\Assets\Resources_moved\Localize\kr`，也支持 `--remote-path` 或 `--host` 远程 SSH 提取）。
  - 中文基线由 `scripts/llc_snapshot.py` 获取最新上游 LLC Release（统称「LLC 译名」，非游戏官方汉化）。
  - 严禁回退到已废弃的官方 CDN 或旧 Git 子模块。
- 简化单轮翻译流水线（不强制二次复核）：
  1. `prepare`：拉取 KR 与 LLC 快照、计算 diff、构建 `translation_memory.json` 并按预算切分分片。
  2. 翻译分片：逐分片参考 `glossary.json` / `context.json`（及本轮快照中的 LLC 原文件）翻译一遍，写入各分片 `translations.json`。
  3. `merge` & `validate`：合并为 `translations.json`，校验全量覆盖、防原文篡改、无韩文残留、富文本标签/占位符/换行一致。
  4. `package`：合并语言树、补齐字体与上游授权协议，打包 `build/latest.zip`；随后可本地安装或按需发布。
- 术语与格式约束：
  - 严格遵循 LLC 既有规范译名（如 `오트쿠튀르::`=高级定制::、`르누아르`=黑派、`르루주`=红派、`원레그`=单脚人、`간수`=看守、`죄책감`=负罪感、`통제자`=管制员、`도상구축`=图式构筑等），避免无依据改译。
  - 不修改 ID、model、控制标记；严格保留富文本标签（`<color=...>` 等）、`{0}` 占位符、`[Token]` 和换行符数量；不得残留韩文。
- 回归测试：`python -m unittest discover -s tests -v`。
- 安装脚本 `scripts/Install-LimbusTranslation.ps1` 须保持支持 `-WhatIf`、自动备份与失败回滚；未在游戏内实测前不宣称游戏内验收通过。
- 保留用户改动，不自动提交。
