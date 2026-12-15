# AGENTS.md — AI 协作规则（Claude / WorkBuddy 等都读这份）

《地牢突袭 · Dungeon Raid》= 单文件 HTML 游戏 + Cloudflare Worker 后端 + 重放防作弊验证。
**任何 AI 助手在本仓库动手前，先读完这份文件。** 它是双方共同的唯一规则源；`CLAUDE.md` 指向它，架构细节见 `ARCHITECTURE.md`。

---

## 0. 多 AI 协作纪律（本仓库由多个 AI 助手并行维护）

- **动手前、提交前、发布前都先 `git pull --ff-only`**（成员在不同机器/系统，极易各自落后）。
- **小步提交、勤推**；commit 标题带出处前缀（如 `[workbuddy]` / `[claude]`），让 `git log` 一眼看清谁改的。
- **同一时间只让一方碰那两个大 HTML**（`dungeon-raid*.html` 冲突最难解）；要改先在对话里说一声或先推。
- **不重写已推送的历史**（不 force-push、不改已 push 的 commit）。
- **尊重 `.gitignore`**：临时文件（`dr_commit_msg.txt`）、密钥、`public/`、`node_modules/` 一律不提交。曾因 `git add -A` 把 `dr_commit_msg.txt` 误扫进仓库——别再发生。

---

## 1. 不可破的硬约束（谁改都不能违反）

- **录像确定性重放 = 防作弊命根**：任何新录制的玩家动作都必须接进 `dispatchReplayAct`；保证「同种子 + 同操作序列 → 同结局」。gameplay 路径**禁止** `Date.now()` / `Math.random()`，随机必须走种子 PRNG（`srand`/`rnd`）。
- **`verify.js` 判定只能严格相等、且取自重放真实值**：`source='play'` 要 turns/level/gold 三项全等；`cleared` 要真破关且等级吻合。**禁止** “挑最接近声称值的解释”“跑出≈声称就算过”这类 select-to-pass 逻辑（tut 兼容用 OR 语义：任一确定性解释满足严格判定才算过）。重放热路径**禁止**逐回合 `console.log`（调试输出用 `DEBUG` 环境变量门控）。
- **`engines.json` 的 sha256 只由 release 脚本写**，谁都别手敲；它只用来「校验这份文件是不是该版本」，不用来反推版本。
- **正式版 `dungeon-raid.html` 不准手改**：两个 HTML 只许差 `const DEV` 一行；dev→prod 同步只能由 release 脚本做。
- **密钥永不进仓库**：`VERIFY_SECRET` / `VERIFY_PUSH_URL` / `RENDER_PING_URL` / `GH_DISPATCH_TOKEN`、验证器 onrender 原址——只存在于 Cloudflare Worker / GitHub Actions / render 的环境变量里，**别 print、别写进代码或文档**。
- **VERIFY_SECRET / ADMIN_SECRET 运维记忆**：从仓库根执行 `npx wrangler secret list --config deploy/worker/wrangler.toml` 可确认 Cloudflare Worker 已配置 `VERIFY_SECRET`、`ADMIN_SECRET`；Wrangler 只显示名称、不能读回值。手动运行验证器需由用户在本地注入 `VERIFY_SECRET` 后执行 `node verify.js`；执行 `bash deploy/dr.sh classify|delete|feedback-status|feedback-delete|prune|wipe` 等管理命令需本地注入 `ADMIN_SECRET`。不要把密钥值写入仓库、文档或日志。
- **正式版存档跨版本不兼容**（从头开始）；dev 存档不受版本限制。
- **后端 schema 变更走 D1 迁移框架**：迁移 SQL 放 `worker/migrations/`，从仓库根执行 `npx wrangler d1 migrations apply dungeon-raid-scores --remote --config deploy/worker/wrangler.toml`，勿手敲 SQL。

---

## 2. 版本与构建

- 版本号 `v主.次.修`：**不影响 verify / replay 兼容边界**的小改 / 修 bug / 调参 / UI 文案 → **修**；任何会影响 **verify / replay / 版本分桶 / release 验证语义** 的改动 → **次**（包括新 Boss / 职业 / 机制，以及其他会开启新兼容期的变更）；大重构 → **主**（大版本先问用户）。页面 `const VERSION` 与 CHANGELOG 同步。
- **凡是 verify / replay 影响改动，都要在对应 CHANGELOG 版本节正文加入一行 `> Version-Impact: verify`**；未标记时默认按 patch 处理。release 脚本会据此拒绝“应升次版本却只升修订号”的发版。
- **两个 HTML，仅 `const DEV` 一行不同**：开发版 `dungeon-raid-dev.html`（`DEV=true`），正式版 `dungeon-raid.html`（`DEV=false`）。
- **默认只改开发版**。正式版晋级需用户明确指示。
- **两套发布脚本必须行为一致**：`dr.sh`（bash）与 `dr.ps1`/`dr.bat`（Windows）做的事必须等价——只翻 `const DEV` → 先跑版本闸门 → 把正式版 sha256 写进 `engines.json` → 嵌入 CHANGELOG → 提交/推送/部署 Pages → 打/更新 GitHub Release（tag 取正式版 `const VERSION`，notes 取 CHANGELOG 对应节）。**改了其中一套的 release 逻辑，必须同步改另一套**，否则两边发出来的版本会不一致。
- **commit message 必须在 release 前当场写新**：`dr.sh release` 读 `/tmp/dr_commit_msg.txt`。曾因复用陈旧文件，commit 标题串成上一版本号——发版前务必重写它。

---

## 3. 发版闸门（dev-first，二次确认）

1. 所有改动**先进 dev**（可 commit）。
2. **跑回测、呈回测报告**（见 §4）。
3. **等用户明确确认**（“发”）后才 `bash dr.sh release`。**绝不改完就自动推 prod。**
4. 想让用户先在 dev 站实测：单独 `bash dr.sh deploy`（不动正式版）。
- 固定顺序：**写完 CHANGELOG 新版本节，紧接着更新 README 两份语言文件（`README.zh-CN.md` / `README.en.md`）**；若入口摘要或导航有变化，再同步更新根 `README.md`。别只写 changelog 漏掉文档。提交免确认、用多段 `-m`。
- CHANGELOG 版本节必须始终按版本号倒序排列（最新版本在最上方）；新增版本要插入正确位置，不能让 patch/minor 版本交错。
- 每次准备修改仓库前，先检查 GitHub 上当前未关闭的 Issue，并读取线上留言板（`GET https://api.dungeonraid.win/feedback?limit=30`），确认是否已有相关任务、用户反馈、冲突或协作约定，再开始编辑。
- 每个 `vX.Y.0` 版本都必须创建对应的 GitHub Release；发版完成前确认 Release 已存在，不能只推送提交或部署 Pages。

---

## 4. 测试（改完必跑）

- `bash dr.sh test` —— 一把跑全部（finale/milestone/save/stick）。**红着不准发**。单独跑见 `test/`：
  - `test/finaletest.js` 终局/破关烟测（也验证脚本能解析）。
  - `test/milestonetest.js` 50/100/200/350 转职链 + 跨界技能 + 重放一致。
  - `test/savetest.js` 存档版本兼容。
- **测试相关文件统一放入 `test/` 体系**：新增 smoke test、回测脚本、排行榜分析/回归工具、Worker 侧测试时，优先放进 `test/` 及其子目录（如 `test/tools/`、`test/worker/`），不要再散落到仓库根目录。
- **部署相关文件统一放入 `deploy/` 体系**：新增发布脚本、Pages/Worker 部署配置、运维辅助脚本时，优先放进 `deploy/` 及其子目录，不要继续散落在仓库根目录。
- **平衡相关改动**（新职业/数值/机制）还要跑 `node test/tools/playtest.js [--report]`（读正式版；`--dev` 读开发版；`--clearsweep [--upsweep]` 全职业线扫描），并把报告呈给用户。

---

## 5. UI：一屏原则

- **每个 overlay 卡片页面内容高度别超过 iPhone 15 Safari 一屏（约 650–700px 可视高），宁可更短。** 文案从简、次级按钮单行、能拆两步就拆。新增/改动任何弹层都按此自检。

---

## 6. 后端 / 验证链

- Worker：源码 `worker/src/index.js`；部署配置 `deploy/worker/wrangler.toml`；从仓库根执行 `npx wrangler deploy --config deploy/worker/wrangler.toml`。排行榜只展示 `verified=1`；`agent`(human/ai) 分人类榜/AI 榜。
- 重放验证器：`verify.js`（核心）/ `verify-server.js`（render 常驻）；GitHub Actions 定时跑 `verify.js` 兜底 + 保活 render。完整架构、免费额度、密钥放哪、运维速查全在 **`ARCHITECTURE.md`**。
- 查询最近是否有人提交成绩：直接查 Cloudflare D1 的 `scores` 表，不要用公开 `/top` 榜单推断提交时间。`created` 是 Unix 毫秒；最近 48 小时条件为 `created >= (unixepoch('now')-172800)*1000`，同时统计 `verified` 和 `agent` 状态。
- 腾讯云 seed 池使用 systemd 的 `SEED_VERSION` 指定当前版本。库存目标为 20 枚，少于 5 枚时后台立即补货，并每 5 分钟检查一次。发版后同步 `SEED_VERSION`，执行 `systemctl daemon-reload && systemctl restart seed-pool`。 当前版本库存按 `weekday + SEED_VERSION` 分开统计。每次正式版发布后，必须登录腾讯云更新 `/etc/systemd/system/seed-pool.service` 中的 `Environment=SEED_VERSION=vX.Y.Z`，执行 `systemctl daemon-reload && systemctl restart seed-pool`，并用 `curl -X POST https://api.dungeonraid.cn/seed?race=human&version=vX.Y.Z` 确认响应头为 `X-Seed-Source: tencent-pool`。
