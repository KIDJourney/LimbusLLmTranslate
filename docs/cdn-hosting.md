# CDN 托管与静态分发架构文档

本文档说明边狱公司汉化补丁官网与更新清单的纯 CDN 托管架构、缓存策略、部署命令、回滚方案及新版发布激活流程。

---

## 1. 架构概览

### 1.1 资产优先纯静态架构 (Asset-Only Workers Static Assets + R2)

系统采用全边缘无服务器架构，彻底移除了对旧 VPS 源站 的运行时依赖与回源路径：

```
客户端请求 (浏览器 / Windows 更新器)
                  │
                  ▼
   Cloudflare Anycast 边缘网络
                  │
      ┌───────────┴───────────┐
      │                       │
      ▼                       ▼
【limbus-cn.deadfish.win】   【limbus-cdn.deadfish.win】
Workers Static Assets        Cloudflare R2 对象存储
 (纯静态资产站 / 清单)         (汉化补丁 / 更新器 ZIP)
      │                               │
      ├─ index.html / styles / js     └─ LimbusTranslation.zip
      ├─ assets/*.png (立绘/地图)      └─ LimbusUpdater.zip
      ├─ latest.json (发布清单)
      └─ _headers (边缘缓存策略)
```

1. **静态站与发布清单 (`limbus-cn.deadfish.win`)**：
   - 托管于 **Cloudflare Workers Static Assets**。
   - 采用纯资产模式（`asset-only`），无 worker 脚本执行消耗，静态资产请求在 Cloudflare 边缘直接响应且免费无限配额。
   - 配置 `not_found_handling = "none"`：请求不存在路径直接返回标准 404，不伪装为 200 SPA 页面。
   - 配置 `site/_headers` 声明边缘与浏览器缓存行为。
2. **发布归档下载 (`limbus-cdn.deadfish.win`)**：
   - 托管于 **Cloudflare R2 存储桶 (`limbus-translation-releases`)**。
   - 存放不可变二进制包 (`LimbusTranslation.zip`、`LimbusUpdater.zip`)。

### 1.2 域名保留与老客户端兼容性

- **保留原有主域名**：静态站与清单继续使用 `limbus-cn.deadfish.win`，下载继续使用 `limbus-cdn.deadfish.win`。
- **100% 兼容历史更新器**：
  - Windows 客户端更新器 (`Update-LimbusTranslation.ps1` 及打包 EXE) 继续请求 `https://limbus-cn.deadfish.win/latest.json`。
  - 清单数据结构与 `schema_version: 1` 保持严格一致，无需修改分发客户端代码。

---

## 2. 缓存生命周期策略

静态资产的缓存规则在 `site/_headers` 中统一声明，边缘网络依据规则执行：

| 资产类型 | 路径规则 | Cache-Control 策略 | 说明 |
| :--- | :--- | :--- | :--- |
| **发布清单** | `/latest.json` | `public, max-age=60, s-maxage=60, stale-while-revalidate=30` | 极短缓存，保证客户端新版本秒级感知 |
| **首页与 HTML** | `/`、`/index.html` | `public, max-age=300, s-maxage=300, stale-while-revalidate=60` | 5 分钟短缓存，兼顾页面展示时效与边缘减负 |
| **未 Hash 静态资源** | `/assets/*` | `public, max-age=3600, s-maxage=3600, stale-while-revalidate=600` | 1 小时缓存，防止图片/地图变更时产生长达一年的旧缓存 |
| **样式与脚本** | `/*.css`、`/*.js` | `public, max-age=86400, s-maxage=86400` | 24 小时缓存 |
| **发布包 (R2)** | `/*.zip` | 外部 R2 配置 (长周期 immutable) | 版本内容哈希强校验，包内容不变 |
| **全局安全头** | `/*` | `X-Content-Type-Options: nosniff`<br>`X-Frame-Options: DENY`<br>`Referrer-Policy: strict-origin-when-cross-origin` | 统一注入基础边缘安全防护 |

---

## 3. 部署与操作命令

部署前请通过环境变量 `CLOUDFLARE_ACCOUNT_ID` 指定目标账户。

### 3.1 凭据获取规范

凭据应存放在受保护的本机目录，禁止在代码、仓库或命令日志中明文记录：
- Cloudflare Workers Token: `~/.claude/secrets/meme_gen/cloudflare_workers_token`
- Cloudflare R2 API Token: `~/.claude/secrets/meme_gen/r2_api_token`

执行脚本前可通过环境变量传入（`CLOUDFLARE_API_TOKEN`）。

### 3.2 规范生产部署操作流程 (必须走 dev-workflow approval 节点)

> **操作规范约束**：
> 为防止未审计的本地临时清单污染线上、避免跨过完整测试与版本一致性检查，**生产操作禁止直接运行 `python3 scripts/deploy_static_site.py` 或 `python3 scripts/activate_release.py` 直连上线**。
> 所有生产发布与站点变更必须严格通过包含人工审核节点（`type: approval`）的统一工作流执行。

**标准生产发布/割接命令**：
```bash
# 启动包含单元测试、版本一致性核对与 Dry-Run 的工作流
python3 .dev-workflow/run.py --workflow cdn-1002-static-assets-cutover
```

工作流安全门禁流程：
1. `test_and_dryrun`：在隔离环境中运行单测、比对待发布清单与生产版本一致性、执行 `wrangler deploy --dry-run` 并生成干跑收据。
2. `deploy_site_approval`：**阻断式人工审核节点**。审核员核对变更细节无误后放行，才触发真正的边缘站点发布。
3. `verify_online`：自动化验收探针，全面校验边缘 200/404、短缓存头、资产哈希以及 R2 包可用性。

### 3.3 辅助工具脚本说明 (仅限本地演练与调试)

以下命令仅供本地开发调试与干跑演练（Dry-Run）使用，禁止绕过 workflow 审批直接操作生产环境：

```bash
# 本地演练校验配置与资产哈希（干跑，不变更远程）
python3 scripts/deploy_static_site.py --dry-run --run-dir .workflow-runs/example-run

# 发布激活演练（Dry-Run）
python3 scripts/activate_release.py --run-dir .workflow-runs/<run_id> --dry-run
```

---

## 4. 故障回滚方案

### 4.1 方案 A：静态部署版本回滚 (推荐优先采用)

推荐优先使用 Workers Static Assets 重新发布已知稳定版本的站点资产。由于 Workers Static Assets 部署是原子性的，重新部署历史版本的静态资产能保持纯 CDN 架构不中断，且无需修改 DNS 或路由规则。

### 4.2 方案 B：Route 剔除回滚 (降级至旧 VPS 源站)

若需紧急下线 Workers 路由降级回源至旧 VPS：

> **重要前提检查**：
> 在执行 Route 剔除前，**必须先确认旧 VPS 上的 `site/latest.json` 清单与当前线上运行版本严格一致**。
> 由于后续新版本发布已彻底切除 SSH/SCP 流程、不再同步更新旧 VPS，旧 VPS 上的清单可能已严重陈旧。若贸然切回陈旧 VPS，将导致线上版本倒退与客户端更新故障。

**回滚原理**：
Cloudflare 针对 `limbus-cn.deadfish.win/*` 的 Worker 路由具有最高优先级。删除该路由规则后，流量将穿透至原有 DNS A 记录所指服务器。

**具体操作命令**：
```bash
# 获取 deadfish.win Zone ID
ZONE_ID=$(curl -s -X GET "https://api.cloudflare.com/client/v4/zones?name=deadfish.win" \
  -H "Authorization: Bearer $(cat ~/.claude/secrets/meme_gen/cloudflare_workers_token)" \
  | jq -r '.result[0].id')

# 查询 limbus-cn.deadfish.win/* 对应的 Worker Route ID
ROUTE_ID=$(curl -s -X GET "https://api.cloudflare.com/client/v4/zones/${ZONE_ID}/workers/routes" \
  -H "Authorization: Bearer $(cat ~/.claude/secrets/meme_gen/cloudflare_workers_token)" \
  | jq -r '.result[] | select(.pattern=="limbus-cn.deadfish.win/*") | .id')

# 删除路由绑定 (流量恢复穿透至旧 VPS，静态资产依然保留)
curl -s -X DELETE "https://api.cloudflare.com/client/v4/zones/${ZONE_ID}/workers/routes/${ROUTE_ID}" \
  -H "Authorization: Bearer $(cat ~/.claude/secrets/meme_gen/cloudflare_workers_token)"
```

---

## 5. 新版发布激活流程 (`scripts/activate_release.py`)

传统 SSH / SCP 写入 VPS 文件的流程已彻底废弃，更新为**本地暂存 → 边缘部署 → 线上验证 → 本地同步**的安全闭环：

```
[流水线产物]
.workflow-runs/<run_id>/artifacts/
  ├─ latest.json
  ├─ LimbusTranslation.zip
  └─ LimbusUpdater.zip
          │
          ▼
1. 校验 Release 包与清单完整性 (SHA-256、版本格式)
          │
          ▼
2. 隔离暂存站点 (复制 site/，用待发布 latest.json 覆盖)
          │
          ▼
3. 调用 deploy_static_site.py 部署至 Workers Static Assets
          │
          ▼
4. 线上自动化验收 (探针探测 https://limbus-cn.deadfish.win/latest.json 与两 ZIP)
          │
          ▼
5. 验证全通过后，才同步写入仓库本地 site/latest.json
```

---

## 6. 2026-10-02 割接上线记录与验收证据

> **状态声明**：
> 本系统已于 **2026-10-02** 完成本次正式割接并全量上线 CDN，本节记录本次割接的真实有效收据与验收证据（作为历史生效凭证，后续状态以各次 release run 为准）。

### 6.1 割接执行 Run 记录
- **工作流运行 ID**: `.workflow-runs/20261002-033557-90c272`
- **人工授权节点**: `deploy_site_approval` (授权人: `user-request-cdn-migration`)
- **部署收据路径**: `.workflow-runs/20261002-033557-90c272/build/public/site-deploy-receipt.json`

### 6.2 Cloudflare 部署元数据
- **部署状态**: `success` (returncode: 0)
- **部署域名**: `limbus-cn.deadfish.win`
- **Current Version ID**: `7c16a8ab-24e3-4186-a894-25fd949424fe`
- **生效清单版本**: `2026092802.02504079.e86b8c53`
- **上传资产数**: 7 个文件 (`_headers`, `index.html`, `styles.css`, `script.js`, `latest.json`, `assets/faust.png`, `assets/map.png`)

### 6.3 线上全量验收证据 (`build/public/online-verification-evidence.json`)
由 `verify_online` 自动化节点执行探测，验收结果全绿 (`passed: true`)：
- **根路径 (`/`)**: HTTP 200，缓存头 `public, max-age=300, s-maxage=300, stale-while-revalidate=60`
- **静态资产 SHA-256 精确匹配**:
  - `styles.css`: `c2c38fb8f81b2384a78837f6e5122905ce046510fd53d4f3cb6d34a9d7fe5186`
  - `script.js`: `05117176ea388e2e732714d528fb6c9ea2d4540e9edaca8716606b3c9ea980c5`
  - `assets/faust.png`: `cc3789fca540fd4d9e9325575acfee186e8fae76fe07a3286f80371610be38cf`
  - `assets/map.png`: `74e963e3a2c067934f47b527be0d6568bf636d5cf3fff74319bbfe6880819d69`
- **不存在路径**: HTTP 404，确认非 SPA 掩盖
- **清单响应 (`/latest.json`)**: HTTP 200，字段完全匹配，短缓存头 `public, max-age=60, s-maxage=60, stale-while-revalidate=30`
- **R2 发布包强校验**:
  - `LimbusTranslation.zip`: HTTP 200，SHA-256 匹配
  - `LimbusUpdater.zip`: HTTP 200，SHA-256 匹配
