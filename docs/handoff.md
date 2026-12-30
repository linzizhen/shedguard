# 交接文档

> 这份文档给「新会话」或「接手的人」看：项目现在在哪、做过什么决定、下一步做什么。
> 读完这一份，就能接着干，不用翻旧对话。
> 操作规范与代码标准见 `AGENTS.md`，本文只记录项目状态与决策。

## 项目一句话

shedguard：面向干燥型地栖守宫（豹纹、肥尾）的**软硬结合蜕皮监测产品，当前软件先行**。硬件负责定时采集与可靠上传，服务端分析，App 负责监测、提醒、护理与蜕完确认；手机拍照是辅助查验，现有摄像头是兼容与联调来源，均不替代最终硬件产品目标。

> 2026-11-11 产品收缩：**弃用「下次蜕皮预测」**（个体周期数据凑不出统计量），改为「看到蜕皮白皮就提醒」的单图检测闭环。

## 当前阶段

**2026-12-30　P48-B/C 的 v10 实验完成，下一步为 P52-B 与 P48-D 真实机位验证。** 用统一审核表的二态判定构建 331 张的 v10，新增 82 张训练图，按后续人工判定修改 1 张训练标签，v9 的验证和测试集保持原样。按验证集选择的 v10g-s43 测试判对 28/38（误报 4、漏报 4、弃权 2），既有候选 v9g-s44 判对 30/38（4、3、1）。同一张蜕皮照片的 10 帧翻拍中，v10g-s43 判蜕皮 0 帧、v9g-s44 为 10 帧。单视频一帧对照也未表现出稳定优势。保留默认 v2 和 v9g-s44 候选，无需等全部网图审完。见 [实验记录](specs/2026-12-18-dataset-v4-design.md#12-v10-人工审核增量实验) 和本地 `ml/runs/gecko-state-v10/`。

**2026-12-18：用户实测后指出识别准确率不行，P48 完成首轮数据集重整理与候选重训。** P48-A 审计发现 `gecko-state-v2` 存在跨划分近重复（精确重复 8 组 16 张、base 重复 27 组 54 张、dHash ≤ 8 有 42 对其中 22 对跨 split）、38 张 normal 带 `gecko-abnormal` 标注、大量非目标物种（变色龙 / 鬣蜥 / 鬃狮蜥等）且**物种与标签混杂**（目标豹纹 / 肥尾守宫在 v2 中仅约 107 张）；v2 自评 train 0.9732 / valid 0.9427 / test 0.9375，但 47 个错误中 35 个为 normal→shedding 误报，旧测试集目标物种 11 张上仅 0.7273。P48-B 产出 `gecko-state-v4`：从 v2 目标子集 93 张 + `data/collected_crops` 经 CLIP 筛选并人工复核 151 张，剔除 abnormal、误筛物种与近重复组后共 **244 张（train 99 normal / 73 shedding、valid 21/15、test 21/15）**，分组隔离划分，含 `manifest.csv` / `stats.json` / `dataset_card.md`；人工复核清单 `data/state-dataset-v4-curation.csv` 与构建脚本 `ml/build_state_dataset_v4.py` 入库；不删 L1、不覆盖 v1/v2/v3。P48-C 三个候选重训：v4 基线测试 0.7778、v4a 强增强 0.7778、**`gecko-state-v4b`（强增强 + 冻结前层只训 layer4+fc）0.8611**（normal P/R 0.944/0.810，shedding P/R 0.778/0.933）；同干净测试集 v2 为 0.7222（normal 召回 0.571、shedding 精确率 0.609）；v4b 把用户黄色守宫图 `090011...` 从 v2 的 shedding 0.9988 改判 normal 0.9956。**默认部署仍为 v2**，临时检测页已切到 v4b 供用户实拍验证（`http://localhost:8030/`，模型 `gecko-state-v4b`）；真实饲养箱数据仍为 0，待用户提供带真值标签照片做 P48-D。详见 `docs/specs/2026-12-18-dataset-v4-design.md`。提交 `84d51b0`、`b7ac843`、`b74d4be`，经合并 `946f389` 进入 `develop`；合并后 CI 运行 `50203281356` 三路全绿。目录索引与完整性校验已补齐：`ml/datasets/README.md`、`gecko-state-v4/README.md`、`verification.json`（244 张 = manifest 244 行、0 重复 / 近重复 ≤8、`dataset_hash` 一致）。同日完成项目目录清理：`.tmp` 约 8.48 GB → 38 MB（删除 Qwen2.5-VL 实验权重、HF/torch/CI wheel 缓存与旧临时验证产物；保留 `p30_key.txt`、`idf.bat` 与演示截图），清理 `.work` 自建 CLIP 模型 / 审计临时文件以及 `.mypy_cache` / `.ruff_cache` / `__pycache__` / `.coverage` / `.expo`；保留数据集、模型、L1 数据、`.work/accuracy-test` 与 `.work/poster`。随后继续整理出 `gecko-state-v5`（260 张：train 124/58、valid 26/13、test 26/13）：人工剔除 v2 来源非目标 / 不清晰 45 张与采集不清晰 7 张，新增人工复核 86 张（normal 79 / shedding 7），并加入 Bilibili 视频 ID 分组修复 4 个视频跨 split 泄漏（丢弃 1 个混标签视频组）；校验通过（无 SHA 重复、无跨 split 视频泄漏、无标签冲突）。候选模型 v5 在 v5 测试集 0.7692、v5a 0.6667，均未超过 v4b 的 0.8462（v2 0.641）；**默认模型仍为 v2、临时页仍用 v4b，v5 作为下一轮继续复核与训练的数据基线**。新增 `ml/build_state_dataset_v5.py` 与 `data/state-dataset-v5-curation.csv`，详见 `docs/specs/2026-12-18-dataset-v4-design.md` §8。接着产出 **v6**：人工复核 v5 test/valid 剔除 9 张非目标 / 标签不清晰图（`col-S2-27`、`col-S3-24`、`col-S2-33`、`col-S4-07`、`col-S4-22`、`col-S4-34`、`col-S5-29`、`v5-N103`、`v5-N126`），`gecko-state-v6` 251 张（train 119/56、valid 26/12、test 26/12），校验通过；v6 清洗测试集上 v5 0.9474、v4b 0.9211、v6 候选 0.8158、v2 0.6316（38 张样本，1 张约 2.6%），最新数据集统一用 v7，默认模型仍为 v2、临时页仍用 v4b；见规格 §9。随后产出 **v7**：继续复核 v6 的 agent_v5 新样本，剔除 `v5-N113`（冠纹守宫类）/`v5-N024`/`v5-N119`，将 `v5-N013`、`v5-N004`、`v5-N134`、`v5-N115` 从 normal 纠正为 shedding（`v5-N133` 因与近重复组 `v5-N049` 冲突整组丢弃）；`gecko-state-v7` 247 张（train 115/58、valid 24/13、test 24/13），校验通过；v7 清洗测试集上 v5/v6 0.9730、v4b 0.9189、v7 候选 0.8919、v2 0.6757（37 张，1 张约 2.7%），**最新数据集用 v7**，默认模型仍为 v2、临时页仍用 v4b；见规格 §10。**随后发现跨版本 split 泄漏并完成 v8 固定划分**：v4b/v5/v6 与 v7 valid+test 有 33/49/32 张训练重叠，旧跨版本对比分数作废；v8 固定沿用 v7 valid/test，修正 test 标签（`v5-N001` 及近重复组 normal→shedding）、剔除 `col-S4-11`、补 12 张未用 Top80 人工复核候选（5 shedding / 7 normal；`T051`/`T038`/`T018` 进 test，其余进 train），产出 `gecko-state-v8` 258 张（train 121/61、valid 24/13、test 24/15），校验通过。干净固定 test 评估：v7 模型 0.9231、exp03（v7 train，seed123+TTA）0.8974、v8 最佳候选 0.8718；8 组配方未稳定超过 v7，阈值保持 0.5；**最新数据集用 v8，干净评估最佳候选为 `gecko-state-v7.onnx`，默认部署仍为 v2**；临时检测页（端口 8030，数据在 `.work/accuracy-test/data`）切到 v7 候选供用户实拍，待用户提供真实饲养箱带真值标签照片做 P48-D。多智能体子任务报告在 `.work/agents/{data-audit,model-exp}/report.md`（未入库临时产物，结论已写入规格 §11）。

**2026-12-17：P46 已由 PR #1 合并进 `develop`（`34a943b`），CI 全绿；P47 硬件路线开放评估与采购基线文档已落盘。** P46：`07079e9` 修复图片列表、metadata、原图及短时媒体令牌的跨账号读取并补 4 个回归；`4656004`、`6625487` 完成监测 / 记录 / 设备 / 我的四 Tab、监测总览、设备中心、来源宠物关联、首次向导和状态纯函数测试；`a1d4f8b` 修复 Python 3.13 最新 NumPy 类型存根触发的 mypy 错误；`7396aa1`、`8fdd05c`、`12a43e9` 与合并 `34a943b` 同步计划、规格、产品定位与 CI 记录。服务端本地 647 项、覆盖率 94.12%、mypy 与 Ruff check 通过；App `npm test` 20 项、TypeScript、Expo lint、Web 构建通过；PR 最终 CI `49996294469` 与合并后 `develop` CI `50002848877` 均三路全绿。P47：用户 2026-12-17 要求「不要再局限于 ESP32-S3-EYE，思路打开」，先做硬件需求方案供后续直接采购；已新增 `docs/specs/2026-12-17-hardware-requirements-design.md`，并同步 `plan.md`、`product.md`、`AGENTS.md` 与本文件。推荐首单：成品 RTSP 摄像头（立即取真实数据）+ ESP32-S3 套件（自有硬件最低验证），预算允许加 Pi Zero 2 W 画质对照；不代下单、不锁定量产芯片。**采购渠道已按用户 2026-12-17 指令定为京东**（优先京东自营 / 品牌官方旗舰店），规格 §6.0 已补京东搜索关键词、店铺优先级与下单核对；预算档位与下单时间仍待用户确认。渠道记录提交 `faca3b7`，合并 `3dee9a8`，CI 运行 `50009403651` 三路全绿。P47-A 文档已提交 `7bd430a`、`34c52be`，经合并 `8019668` 进入 `develop`；合并后 CI 运行 `50007786438` 三路全绿；P47-B 待用户确认预算档位。响应式截图、真机推送、正式硬件上板、真实连续数据与 Debian 服务器实跑仍未验收。

- GitHub：`https://github.com/linzizhen/shedguard`；`develop` 已包含 P46 合并 `34a943b`、P47 文档合并 `8019668` 与京东渠道记录 `228c9ad`（对应 CI 均通过）；`main` 仍为 `v0.2.0`（`a582b36`）。
- 分支：P48 改动已通过 `feature/dataset-v4-reorg` 合入 `develop`（`946f389`），合并后 CI 运行 `50203281356` 三路全绿；每块本地检查后提交、合并 `develop` 并上传，CI 通过才继续；PR #1 正文与评论已按 P46 最终交付记录补齐。
- 现场边界：保留 6 份既有路径迁移 / 踩坑文档的未提交现场差异，不混入 P48 提交、不删除或重置。没有实物、真实日序列、GMS 推送和 Debian 服务器验收的事项保持未验证。

以下为按时间保留的历史交付记录；当前主线以本节首条及 `docs/plan.md` §4 为准。

**2026-12-17：P47-A 硬件路线开放评估与需求 / 采购基线落盘。** 用户要求「不要再局限于 ESP32-S3-EYE，思路打开」，并先做硬件需求方案供后续直接采购。规格 `docs/specs/2026-12-17-hardware-requirements-design.md`：§2 核对现有上传契约与固件缺口（只 640×480、4 MB SPIFFS 仅存 7 张、HTTP 无 TLS、未发设备令牌）；§4 给出可测需求（≥ 2 MP JPEG、水平 FOV 60°–75°、工作距离 10–60 cm、UTC 时间误差 ≤ 5 s、≥ 48 张 / 24 h 补传队列、断网补传、玻璃夹持等）；§5 对比 MCU（ESP32-S3、XIAO Sense、Freenove）、Linux 单板（Pi Zero 2 W + Camera Module 3）、成熟 RTSP 摄像头与旧手机；§6 给出可直接下单清单：A 成品 RTSP 摄像头约 ¥155–340、B ESP32-S3 套件约 ¥170–360、C Pi 套件约 ¥330–560、D 通用工装 ¥40–110，推荐首单 A + B + D 约 ¥370–810，含 C 约 ¥700–1400（参考价 `[待核实]`）；§7 定 72 h 同箱对比验收标准。暂不买红外 / 补光 / 温湿度传感器 / 电池 / 模具 / 认证样机。已提交 `7bd430a`、`34c52be`，经合并 `8019668` 进入 `develop`；合并后 CI 运行 `50007786438` 三路全绿。2026-12-17 用户确定采购渠道走京东（优先京东自营 / 品牌官方旗舰店）；规格 §6.0 / §6.7 已补京东搜索关键词、店铺优先级与下单 / 到货核对。渠道记录提交 `faca3b7`，合并 `3dee9a8`，CI 运行 `50009403651` 三路全绿。**未下单、未采购**，等待用户确认预算档位与饲养箱信息后进入 P47-B。

**2026-12-11：P40 安全与部署基线全部完成（1–6）。** 可信代理真实 IP、备份与恢复、`/metrics`、安全默认值、密钥轮换、**Docker + Caddy 部署（本机容器实测通过）**、**PWA 可安装**。服务端 **643 测试 / 覆盖率 94.05% / ruff 与 mypy（172 文件）全绿**，App `tsc` / `eslint` / 单测全绿，CI 在 `8a26c06` 通过。部署文档 `docs/deploy.md`；服务器目标 `/opt/shedguard` + `/var/lib/shedguard`（Debian 13，需用户侧执行）。

**2026-12-11：P40 安全与部署基线进行中（1–5 的配置已落地）。** 已完成：可信代理真实 IP、SQLite 备份与恢复、`/metrics`、安全默认值（照片 90 天 / 限流 60 次）、密钥轮换（`SHEDGUARD_SECRET_KEY_PREVIOUS` + `rotate_secret.py`）、**容器化部署文件**（`Dockerfile`、`deploy/compose.yml`、`deploy/Caddyfile`、`docs/deploy.md`）。用户 2026-12-11 补充的工作纪律已写进 `AGENTS.md` §十三：每块做完先扫描检查、质量门全绿再上传、上传后必看 CI、删除文件前先扫描。服务端 **643 测试 / 覆盖率 94.05% / ruff 与 mypy（172 文件）全绿**。部署目标：局域网内 Debian 13 服务器（`/opt/shedguard` + `/var/lib/shedguard`，服务器已装 Docker）。**容器构建与 HTTPS 尚未实跑**（本机无 Docker）。

**2026-12-10：P39 产品闭环完成（六项全部落地）。** ①多宠物切换 ②判错反馈（`state_corrections`，迁移 `0014`）③护理清单 ④蜕完检查（迁移 `0015`）⑤**本周小结**（`GET /api/v1/weekly-summary`）⑥**摄像头今日状态**（`GET /api/v1/cameras/today`）。下一步 P40 安全与部署基线。服务端 **607 测试 / 覆盖率 93.55% / ruff 与 mypy（166 文件）全绿**。

**2026-12-04：P38 数据主权四项全部完成（④ 账号找回）。** 注册返回一次性恢复码（库里只存 sha256），`POST /api/v1/users/recover` 换发新令牌 + 新恢复码、旧的立即失效；`POST /api/v1/users/me/recovery-code` 在登录态换新码、不掉线。迁移 `0013`。服务端 **580 测试 / 覆盖率 93.38% / ruff 与 mypy（154 文件）全绿**；App 高级设置新增「生成恢复码 / 用恢复码找回」。下一步 P39 产品闭环。

**2026-12-04：P45「蒙白期三条路线对照试验」完成，选定 C（相对自身基线时序）。** 组队跑完 A 人工审阅 / B 本地 VLM / C 相对基线：C 19/25 分（合成 30 天 alert 精确第 12 天、0 误报、缺图标 missing、灯光漂移 0 误报）；A 11 分（v2 审阅包可判读但已标注正样本 0，许可多为 CC-BY-NC）；B 11 分（正式产物未落盘，实跑 10/10 与 30/30 全判 opaque，判定退化不可用）。**结论：C 做主路线，A 留作标注/抽检，B 暂不做。** 详细评分与失败模式见 `docs/opaque-approaches-2026-11-30.md`。C 落地的前提是「同一只守宫 + 固定机位 + 连续日序列」，真实日序列仍为零，所以下一步是拿到第一段真实序列，而不是继续写代码。

**2026-11-30：P38③ 图片短时签名（后端完成）**——`POST /api/v1/users/me/media-token` 签发 5 分钟短令牌，图片与萌照读取改为「Bearer → `?media_token=` → 旧 `?token=`」三级；无 `secret_key` 时签发接口 503，不退化成不校验。服务端 561 → **573 测试**／覆盖率 **93.41%**／`mypy` 152 文件全绿。**App 端仍是 `?token=`，待接入（与「导出我的数据」按钮一起做）。**

**2026-11-30：发布 0.2.0**（`CHANGELOG.md` 有完整内容与已知限制）。`main` 从 `v0.1.0` 推进到本次发布，版本号统一 `0.2.0`；仓库做过一次清理（`.tmp` 236 MB → 54 MB，删 279 个一次性目录与临时脚本/日志，保留演示数据、截图、`p30_key.txt`、`idf.bat`）；`docs/data-inventory.md` 与内测规格已入库；GPU 推理半成品留在 `git stash`（消息「wip: GPU 推理半成品」），需要时 `git stash pop` 取回。

**2026-11-30：P38「数据主权与账号」开始，第①项「删除我的全部数据」已完成**——用户定调「作为商业级产品，该有什么就得有什么；硬件缺失不影响，先把现在能做的做好」，主线从「等实物 / 等用户」改为按商业完整度倒推（P38 数据主权 → P39 产品闭环 → P40 安全部署 → P41 工程可靠性 → P42 App 收口 → P43 模型治理）。新增 `DELETE /api/v1/users/me`：删账号名下宠物、蜕皮记录、提醒、推送设备、摄像头（含加密凭据）、萌照与反馈、贡献样本，以及关联的图片**文件**与衍生指标/状态，返回 204 且 token 立即失效；App 在「高级设置」加红色「删除我的全部数据」（二次确认，删完自动换新空账号）。服务端 553 → **557 测试**／覆盖率 92.50%／`ruff` 与 `mypy`（148 文件）全绿。同日完成第②项 **`GET /api/v1/users/me/export`**：打包 `pets / shed_records / alerts / images.json + 原图`，与删除共用同一套 owner 推导口径，临时包响应后自动清理；服务端 → **561 测试**、`mypy` 149 文件全绿。

**2026-11-27：P37 视觉层级重构「阶段一」完成**——用户以产品经理视角给出四条可度量原则（一二级文字排版 / 文字淡化弱化 / 视觉主次 / 留白区），指定先改令牌 + 首页 / 记录 / 我的三屏、出图对比。根因不是配色而是令牌粒度（`bodySm` 一个字号兼四种角色、三档灰相邻只差 `0x08`、组内外间距都是 16）。现在字号收敛为九档一角色、灰阶拉开三档、新增 `tight 12` / `group 40` 与 `Group` 组件，三屏按新层级重排，`tsc` / `eslint` 全绿，三张 500×1000 截图已出（`.tmp/self2/`）。**等用户确认后铺剩余 11 屏。** 详见「下一步」第 33 条。

**Phase 1 完成（M1→M7）+ M8 App 配套后端接口 + M9 App 骨架 + M10 App 四屏 + 网络图复核重训 v2 + M11 蜕皮检测提醒链路（服务端一期）完成——后端能收图、去重、归档、按天查询、收敛成序列、记录蜕皮事件、对单帧算出体表指标、按时序判定异常、对每张图识别蜕皮状态；App 提供宠物档案、手动蜕皮日志、拍照查验、知识库、风险评估五组接口（预测接口保留但标 Deprecated）；**上传图片后服务端自动跑「指标 → 状态判定」，判定为「正在蜕皮」且状态发生跃迁时生成 alert 并通过 Expo 推送**，另有 devices 注册/注销与 alerts 查询/已读接口。App（Expo SDK 58 + React Native + TypeScript）三 Tab 完成：拍照、蜕皮记录、我的（知识页收进「我的 → 蜕皮知识」），另有卡皮风险评估问卷页与三步首次向导。分类器 v2 测试准确率 0.9286。**固件骨架（Phase 3 一期）已完成：ESP-IDF v5.4.4 工程，WiFi/NTP/板载 OV2640/白天窗口定时抓拍/multipart 上传/SPIFFS 补传队列，`idf.py build` 编译通过（未上板实测，手边无实物）。App 已完成 M12 提醒链路接入：日志屏蜕皮提醒横幅 + 提醒详情页（抓拍原图、自动已读）、`expo-notifications` 推送注册与 `POST /api/v1/devices`、设置屏设备编号绑定宠物。下一步：固件上板联调。**2026-11-12 完成 P16 鉴权与多用户隔离**：匿名账号（`POST /api/v1/users/anonymous`）+ Bearer 令牌，宠物/日志/提醒按用户隔离，App 增加「身份」卡片与 401 自动重注册，固件上传改走共享设备令牌。**同日完成 P17 设备健康兜底提醒**（`device_silent` / `no_detection` 两类提醒 + 后台每 10 分钟扫描）、**P19 CI 修复**（根因是 `requirements.lock` 指向本地合成的非公开版本，CI 改为按 pyproject 区间安装）、**P18 仓库侧就绪**（`app/eas.json` 三 profile、`expo-dev-client`、Android 明文流量开关、`docs/push-setup.md` 手册，待 EAS 构建装机）、**P21 App 新手向交互重做**（三步向导、四 Tab 降三 Tab、拍照页只留一个圆形大按钮、结果页只说人话结论、服务器地址与身份重置收进「高级设置」、知识页移出 Tab）。**2026-11-13 完成 P22–P25**：P22 鲁棒性测试与阈值标定（组合退化下蜕皮召回 0.9231 → 0.6374，离焦最伤且越糊置信度越高，故不改默认阈值）、P23 照片保留策略与 P24 请求速率限制（均默认关闭）、**P25 每日萌照**（近景优先选片 + 正方形裁切 + dHash 去重，App 首页萌照卡、相册、详情反馈、设置页，迁移 0008）。**2026-11-16 完成 P30 摄像头接入层（路线 C 的第一步）**。用户拍板不走自研整机，改为「用户自购支持 RTSP/ONVIF 的家用摄像头 + 我们做云端判定 + App」。落地：`cameras` 表与迁移 `0010`、`CameraSource` 适配器契约（`RtspSource` / `EzvizSource`）、`SecretBox`（Fernet）加密摄像头密码、6 个接口（含 `test` 不落库与 `snapshot` 走完整流水线）、后台 `poll_once` 定时抓拍、连续失败建 `camera_offline` 提醒、App 摄像头列表页与添加页。抓到的帧以 `device_id=camera-<id>` 进入既有 `images` 表，之后完全复用判定与提醒链路。**2026-11-19 P29 收件箱与整链路实测通过**（详见下文 P29 一节）。**同日完成 P33 公网可达的一体化服务（A 包「能被打开」）**：服务端自己在所有 API 路由之后托管前端构建产物（同一地址既是页面又是接口）、App 在 Web 端自动推断服务地址不再手填、`build:web` 构建入口、Cloudflare 快速隧道与一键启动脚本、手册 `docs/public-demo.md`。**这是用户 2026-11-19 定下的「硬件留到后面，先把软件做通」三段路（A 能被打开 → C 别瞎说话 → B 能装进手机）的第一段，已端到端实测通过（本机对公网网址 10 项检查全过），只剩真机流量验收。** **2026-11-25 完成 P34 App 视觉重做（纸感极简）**：用户第二次否掉界面（「现在的 app 做的太丑了，搭配和配色都重做」），先渲染三版真实尺寸首页 mock 让用户三选一，选定**纸感极简**（纸白底 + 近黑主按钮 + 琥珀小标记 + 纸线分层，无卡片边框无阴影）；据此重写 `theme.ts` 令牌与 `ui.tsx` 组件，并把全部 14 个页面 + 3 个组件重做。顺带修掉三个真问题：首页提醒卡读了不存在的 `read` 字段（实际是 `read_at_utc`）、**react-native-web 的 `Switch` 开启态滑块只认 `activeThumbColor`（默认青色）而 `thumbColor` 只在关闭态生效**、禁用态主按钮只降透明度导致灰底白字看不清。**同日完成 P35 输入质量门（C 包「别瞎说话」）**：判定前先量照片本身够不够格——太糊（拉普拉斯方差 < 25）、太暗（CIE L\* 均值 < 18）、过曝（任一通道 ≥250 的像素占比 > 0.20）、没拍到守宫（检测为空）四条门，任一条不达标就直接回「看不清 + 具体原因 + 对应建议」，不把图交给模型硬猜。阈值不是拍脑袋定的：先用一次性探针在 `ml/datasets/gecko-state-v2/valid` 的 349 张图上跑 9 档退化 × 真检测器 + 真分类器（3141 行逐行记录）实测分布，**砍掉了「主体占比」这条门**（检测器会把框撑满画面，baseline p05 已 0.549，无判别力），并把过曝指标从「L\*≥80」换成「近白像素占比」（浅色品系会让前者误杀）。**最重要的一条实测结论：门不会提高模型准确率**——糊图让模型塌缩到预测 `normal`，而 `normal` 占数据 74%，被门拒掉那批里模型错误率反而更低（blur-7：被拒 11.6% vs 通过 21.2%），所以它的定位是「在无法可靠判断时拒绝发言」，验收只能写成行为断言。落地：`domain/quality.py` 纯函数、迁移 `0011` 加 `quality_reason VARCHAR(16) NULL`、`STATE_VERSION` 1→2（旧缓存重算）、`check-photo` 响应加 `quality_reason`、App `resultCopy(state, qualityReason?)` 四套「看不清」文案、标定脚本 `ml/eval_quality_gate.py`。**配置 59 → 64 项，`quality_gate_enabled` 默认 false**（现有测试大量用纯色块当上传图，拉普拉斯方差恒为 0，一开门会集体失真），本机 `server/.env` 已打开，启动日志会打印「输入质量门已启用/未启用」。

- 质量门：**553 个测试 / 0 失败 / 0 错误，覆盖率 93.44%**（门槛 85%）；`ruff check .` All checks passed；`mypy src tests` 145 文件 Success；App `tsc --noEmit` 与 `eslint .` 全绿。
- 冒烟：RTSP 指向不可达地址 → `test` 15.0 秒返回 `unreachable`（抓帧硬超时生效）、`snapshot` 502 `CAMERA_UNAVAILABLE`、列表状态与失败计数正确；配置脱敏只回 `rtsp://...`、`has_secret=true`。
- 两个实现偏差：①`device_id` 用 `camera-<id>`（短横线）而不是规格里的冒号，因为 `validate_device_id` 只允许 `[A-Za-z0-9_-]`；②抓帧不用 OpenCV 的超时属性（FFMPEG 后端不生效），改成线程池 + `future.result(timeout=...)`。
- **未验证**：没有任何真实摄像头参与（失败路径才是验过的）；萤石开放平台的企业资质与应用审核未申请；真实局域网延迟、夜视与玻璃反光下的成片质量未观察。

**2026-11-16 完成 P29 数据贡献（用户自愿分享照片）**：默认关闭，用户打开后由后台自动上传裁剪特写（可另选整张原图，每次蜕皮最多 3 张），路径与元数据不含身份信息，可逐张撤回；迁移 0009，配置 43 → 52，测试 440 → 480，覆盖率 94.06%。**当前无阻塞项可推进**，剩余 P11 固件上板联调、P12 真实数据采集、P18 真机推送、P20 真机自测均需实物或真机；P26/P27 等 P25 用起来的数据与标注，P28 等路线决策；P29 收件箱与整链路已于 2026-11-19 实测通过。**

公开数据调研已完成（见 `docs/data-survey.md`），结论是全世界都不存在「守宫蜕皮时序」数据集，自采是唯一路径。Roboflow 的 `capstone-habql/gecko_1`（1,163 张，Public Domain）已下载到 `data/raw/gecko1/`。它**能**训「守宫在哪」与「皮是否正在掉」，但**不能**训「蒙白」——标注里的蜕皮样本全是皮已掀起的瞬间，没有一张静止蒙白态；而且分辨率与类别强耦合（短边 < 400px 占 90.9%，蜕皮样本几乎全在高清微距图上），直接做三分类会退化成「白背景 + 高清 = 蜕皮」的捷径学习，所以拆成检测器与状态分类器两个模型分别训。

2026-11-09 又做了一轮全网搜索（见 `docs/data-search-2026-11-09.md`）：确认 Kaggle、GitHub、HuggingFace、Zenodo、iNaturalist 上都不存在蜕皮状态标注数据集；从 B 站蜕皮视频（抽帧）、搜狗图片、iNaturalist 收集到 417 张新图片存 `data/collected/`（不入库），全部可见光、无蒙白标注，作为候选池待人工筛选后扩充训练集。蒙白与红外数据依然为零，自采仍是唯一路径。

2026-11-13 又用 Bing 图片搜索补了一轮：元数据 1052 条、下载 512 张，人工删 50 张（重复/AI 图/睫角守宫）后移出 22 张非活体（3D 打印模型、陶土雕塑、扭蛋摆件、游戏截图、图文海报），**剩 436 张**，采集库合计 779 张。这批图里有大量「白底玩具/摆件」被检测器以 0.78–0.91 的高置信度判成守宫，是「确定的错」的典型来源，清洗时已剔除。

后端现状（`server/`）：配置校验（64 个 `SHEDGUARD_*` 项）、结构化 JSON 日志与 `request_id` 贯穿、统一错误契约、`/healthz` 与 `/readyz`、`POST /api/v1/images`（multipart 或裸 body、SHA-256 幂等）、`GET /api/v1/images`（按天分页）、取原图与元数据、`GET /api/v1/series`（每日代表帧与缺失日）、`PUT/GET /api/v1/shed-events`、`POST /api/v1/analysis/{image_id}`（六项体表指标 + 曝光归一化）、`GET /api/v1/series/{device_id}/signals`（稳健 Z 分数与四状态判定）、`POST /api/v1/shedding/{image_id}`（蜕皮状态识别）、`GET /api/v1/series/{device_id}/shedding`（逐日状态与事件推导）；**App 配套六组**：`/api/v1/pets`（CRUD + 级联删除）、`/api/v1/pets/{id}/shed-records`（CRUD + 同日 409）、`/api/v1/pets/{id}/shed-prediction`（中位数±MAD 窗口预测）、`/api/v1/pets/{id}/check-photo`（上传+分类+建议一次完成）、`/api/v1/knowledge/topics`（6 话题静态知识库）、`/api/v1/risk-assessment`（卡皮风险规则引擎）；**提醒链路**：`POST/DELETE /api/v1/devices`（推送 token 注册/注销）、`GET /api/v1/alerts`、`PATCH /api/v1/alerts/{id}`（标记已读），上传后由 `SHEDGUARD_AUTO_PROCESS` 触发后台 `process_image` 自动完成指标+状态并生成 alert（`SHEDGUARD_PUSH_ENABLED` 控制是否真推）；**鉴权**：`POST /api/v1/users/anonymous`（领取匿名令牌）、`GET /api/v1/users/me`，业务接口要求 Bearer，非本人资源返回 404，固件上传用 `X-Device-Token` 校验 `SHEDGUARD_DEVICE_TOKEN`；**设备健康兜底**：后台每 10 分钟扫描，设备静默超 6 小时或连续 5 次未检出守宫时生成 `device_silent` / `no_detection` 提醒；**萌照**：`GET /api/v1/pets/{id}/portraits[/today]`、`GET/PUT /api/v1/pets/{id}/portrait-settings`、`POST /api/v1/portraits/{shot_id}/feedback`、`GET /api/v1/portraits/{shot_id}/image`，后台每 10 分钟按槽位选片（`portrait_ready` 提醒）；**摄像头接入**：`POST/GET /api/v1/cameras`、`PATCH/DELETE /api/v1/cameras/{id}`、`POST /api/v1/cameras/{id}/test`、`POST /api/v1/cameras/{id}/snapshot`，RTSP 与萤石云两类适配器，凭据用 Fernet 加密存库、接口只回 `has_secret`，抓帧有硬超时，连续失败建 `camera_offline` 提醒；**数据贡献**：`GET/PUT /api/v1/contribution-settings`、`GET /api/v1/contributions`、`GET /api/v1/contributions/{id}/image`、`POST /api/v1/contributions/{id}/withdraw`、`POST /api/v1/contributions/export`、`GET /api/v1/contributions/exports/{id}`、`POST /api/v1/contributions/upload-now`。Alembic 十一次迁移在启动时自动升级、CI 与 pre-commit。**551 个测试，覆盖率 93.79%**，ruff 与 mypy strict 全绿。

定位模型（`ml/`）：`yolov8n` 微调 50 轮（RTX 5070 上 3.6 分钟），单类别 `gecko`，测试集 `mAP50 = 0.902 / mAP50-95 = 0.578`，通过 0.85 验收线。导出 `ml/models/gecko-det.onnx`（12.2 MB，不进仓库），已用服务端 `OnnxDetector` 加载真实网图验证，8/8 检出。已知短板：训练集全是可见光，一张红外图都没有。

状态分类器（`ml/`）：`resnet18` 微调 15 轮（约 2 分钟），任务是给检测框裁出的守宫判定蜕皮阶段。**当前只有二态**（`normal` / `shedding`），因为公开数据里蒙白样本是零。基线 v1 测试集准确率 0.911、`shedding` 召回 0.781。2026-11-11 把 343 张网络图人工复核后（只留 88 张干净豹纹守宫图）并入训练集重训出 **v2（`gecko-state-v2.onnx`）**，留出测试集准确率升到 **0.9286**、`shedding` 召回 **0.8125**，作为当前部署模型。导出 `.labels.json`，服务端从它读类别顺序，换模型只需换文件、不改代码。真机冒烟：8 张图 7 张判对，1 张置信度 0.513 被降级为 `unknown`。（v1 与 v3 的模型文件已在 2026-11-18 整理时删除，需要时用 `ml/train_state_classifier.py` 重训。）

2026-11-13 试了 **v3（未部署）**：把 Bing 那 436 张里置信度极端的 298 张并入 train。结果召回上去、精确率下来——测试集蜕皮召回 0.8125 → **0.9062**，但精确率 0.9286 → **0.7838**（正常日约每 10 天误报 1 次），总体准确率 0.9286 → 0.9018。原因是新图的标签是 v1 模型自己预测的，等于把它的误差写进了训练集。**结论：线上继续用 v2，v3 只留档**。同一轮扫描还发现 v2 在 `p(shedding) ≥ 0.80` 时测试准确率 0.9464、精确率 0.9643，优于默认 argmax；但 P22 证明模糊图上置信度会虚高，所以暂不改服务端默认阈值。

**2026-11-13 完成 P22–P24 工程加固**（用户要求「不用手机也能推进」）。**P22 鲁棒性测试与阈值标定**：`ml/eval_robustness.py` 对 461 张图做 21 档退化（分辨率、JPEG、模糊、亮度/噪声、玻璃反光 + 组合退化），共 9681 次推理，报告在 `docs/robustness-2026-11-13.md`。核心结论：同源网图的 0.9286 不代表真实场景——组合退化下 valid 蜕皮召回 0.9231 → 0.6374、test 0.8438 → 0.6562；离焦最伤（模糊核 7 时 valid 召回只剩 0.3626）；**且模糊越重平均置信度反而越高（0.9557 → 0.9770），说明抬高 `state_min_confidence` 拦不住漏报，只会把「确定的错」留在正常类里**。因此本轮**不改**服务端默认阈值，阈值语义（abstain vs `p(shedding) ≥ T` 判定线）列为待真机数据决定。**P23 照片保留策略**：`services/retention.py`，`SHEDGUARD_IMAGE_RETENTION_DAYS` 默认 0（永久保留）；开启后先删磁盘文件再删数据库行，连带清 `frame_metrics`/`shedding_states`，提醒只解除图片引用不整条删。**P24 请求速率限制**：`api/ratelimit.py` 内存令牌桶（key = IP + Authorization 摘要前 12 位），每 60 秒清扫旧 key，`/healthz`、`/readyz`、`/docs`、`/openapi.json` 豁免，超限 429 `RATE_LIMITED`；默认 `SHEDGUARD_RATE_LIMIT_PER_MINUTE=0` 关闭。服务端测试 370 → **400**、覆盖率 95.29%。

**2026-11-13 完成 P25 萌照（近景优先选片）**。服务端：`domain/portrait.py`（选片门槛、打分、正方形裁切、dHash 去重，纯函数）、`services/portraits.py`（设置/生成/反馈 + `scan_once` 后台扫描）、`api/routes/portraits.py`（列表、今日、设置读写、反馈、成品图五类端点）、迁移 `0008_portraits.py`（`portrait_settings` / `portrait_shots` / `portrait_feedback`）、6 项 `SHEDGUARD_PORTRAIT_*` 配置（37 → 43）。App：首页「今天的萌照」卡、`/portrait/[id]` 详情（这张好看 / 不太满意）、`/portraits` 相册、`/portrait-settings` 设置页（开关、每天张数、起止时间）。选片规则：检测置信度 ≥ 0.45、主体占比 ≥ 0.10、高光占比 ≤ 0.35，相对清晰度（当天候选中位数 × 0.8）剔除糊图，按 `0.45×占比 + 0.35×清晰度 + 0.20×居中` 排序，dHash 去重后取第一张。已知偏差：`换一张` 只记 `skip` 不重生成（槽位唯一）、UI 无手动框头（接口已支持 `crop_head`）、`per_day > 1` 时只有第一张推送（提醒唯一键）。服务端测试 400 → **440**、覆盖率 95.15%；App tsc 与 eslint 全绿；Expo Web 430×932 四屏截图核对通过。

**2026-11-16 完成 P29 数据贡献（用户自愿分享照片）**。动机：真实机位数据是我们最缺的东西（自采 0、蒙白 0），靠抓网络图的边际收益已很低（v3 实验证明）。做法：默认**关闭**，用户在「我的 → 分享照片」打开后由后台**自动上传**，不需要任何手工操作（用户明确提出「别让人觉得烦」）；默认只分享**裁剪后的守宫特写**，可另选附带整张原图；每次蜕皮事件最多 3 张；缩略图与元数据都不含宠物名、用户 id、设备号原值或原文件名（设备只用 `sha256(device_id)[:12]`）；重编码会丢掉 EXIF；每张都能撤回（删本地 + 尽力删远端）。服务端：`domain/contribution.py`（路径/元数据白名单/重编码/状态机）、`infra/contribution_upload.py`（`ContributionUploader` Protocol + `HuggingFaceUploader` + `NoopUploader`）、`infra/repository.py` 三个仓库 + `PushDeviceRepository.owner_for_device`、`services/contributions.py`（`enqueue_for_event` / `upload_pending` / `withdraw` / `create_export` + 模块级 `upload_once`）、`api/routes/contributions.py`（8 个端点）、迁移 `0009_contributions.py`（`contribution_settings` / `contribution_samples` / `contribution_exports`）、9 项 `SHEDGUARD_CONTRIBUTION_*`（43 → 52）；上传流水线在 `services/processing.py` 的 `_enqueue_contribution` 里挂接，异常绝不影响提醒。App：`/contribution` 页（总开关 + 整张原图开关 + 分享情况 + 立即发送 + 打包 + 列表逐张撤回）与「我的」入口。两条默认行为被测试钉住：**不开开关不发任何网络请求**、**没配收件箱不假装成功**（返回 `skipped` 且样本仍是 pending，不烧重试次数）。服务端测试 440 → **480**、覆盖率 94.06%；App tsc 与 eslint 全绿；Expo Web 430×932 三张截图核对通过。

**2026-11-19 P29 收件箱与整链路实测通过**。用户建了私有数据集仓库 `linzizhen-lzz/shedguard-contributions` 并配了只对该仓库有写权限的 fine-grained token（写进 `server/.env`，已 gitignore）。新增 `server/scripts/hf_inbox_check.py`：六步自检（读配置 → 验 token → 查仓库 → 上传探针 → 读回 → 清理），一条命令就能判断「收件箱到底通不通」，`--create` 可顺手建私有仓库、`--keep` 留探针。随后在真服务端上跑通全链路：建匿名账号 → 建宠物 → 绑设备 → 开分享开关 → 上传一张图 → 后台判定 `shedding` → 样本入队 → 上传到 HF（落成 `<owner_hash>/<日期>/<sha12>.jpg` + `.json`）→ 撤回。**顺带发现并修掉一个真 bug：撤回只删远端 `.jpg`，不删配对写入的 `.json`，收件箱里会留下孤儿元数据**——`withdraw` 现在通过新增的 `domain.meta_path_for` 按 `remote_paths()` 同一套规则还原元数据路径一并删除，补了集成测试（记录型上传器）与两个单元测试。服务端测试 480 → **523**、覆盖率 93.73%。
- 三个踩过的坑（都记进 `docs/contribution-setup.md` 与脚本提示里）：①HF 新版用 Xet 传文件，缓存目录不可写时整次上传静默失败，必须把 `HF_HOME` 指到可写目录；②`HuggingFaceUploader.store` 用 `except Exception` 吞异常，调用方看不到真实原因，脚本因此加了「失败时重试单文件并打印异常」的诊断；③`upload-now` 必须等后台流水线把样本入队之后再调，否则 `uploaded: 0` 且样本一直 `pending`。
- **推送侧的结论（P18 受阻）**：Expo 的 Android 远程推送走 FCM，而 FCM 依赖 Google Play 服务；用户的荣耀 100 无 GMS，**收不到 Expo 推送**，换 token 或重装 App 都无效。`docs/push-setup.md` 已补这条限制与三条出路（借一台带 GMS 的安卓机做一次性验证 / 改国产推送通道 / V1 只用 App 内提醒）。**P20 真机自测仍可做**——荣耀 100 能装 APK，只是远程推送不通。

**2026-11-16 完成需求与市场调研（未改代码，路线待拍板）**。负责人 m11250 提出「小红书上看下来，启动成本和不可控因素太多，先了解需求和市场」→ 按探路流程跑三路并行调研（需求侧 / 竞品价格 / 成本合规），结论写入 `docs/market-2026-11-16.md`。要点：**成本不是主要障碍**（100 台小批量约 3.3–5.0 万元、物料约 148 元/台；1000 台约 74 元/台），**不可控的才是**——①智能宠物用品退货率是普通用品 3–5 倍并叠加活物售后责任，②3C 含工厂审查 45–90 工作日（+SRRC 再 40–60 天），③「蜕皮提醒一年只用 6–10 次」的需求假设本身未被验证。竞品侧：普通人「保温 + 保湿 + 远程看 + 记录」的替代组合约 320 元（加热垫 + STC-1000 温控 50–80、温湿度计 2 个 40–80、萤石 C6c ￥189 起、ExoKeeper 免费版），记录已被免费 App 做满、**识别层已有 B 端模组供给**（爬宠 AI 模组软文，未验证），唯一空位是「自动判定正在蜕皮并主动提醒」。信源限制：小红书有登录墙、贴吧/知乎 403、搜狗转反爬、百度约 15 次后封禁，证据链主要靠 B 站搜索 API + 品牌官网 + App Store。**风险提示：调研不含任何销量与付费数据。** 四条路线（A 整机 / B 纯软件 / C 成品摄像头 + 软件层 / D 与厂商合作）对比见文档 §5，**决定前不开工新主线**（`docs/plan.md` §4 与 §7 已登记）。

## 已经定下来的决策

| 决策 | 结论 | 理由 |
|---|---|---|
| 产品切口 | 蜕皮识别 | 卡皮会导致趾头/尾巴坏死甚至死亡；现有产品只解决环境稳定 |
| 不做 | 自动喂食、控温湿、整箱产品、诊断 | 喂食是玩家唯一乐趣；整箱要打供应链价格战 |
| 硬件 | 路线开放评估中（P47）：ESP32-S3-EYE 仅现有原型，不再作为唯一选型；候选含低功耗 MCU、Linux 单板、成熟 RTSP 摄像头、旧手机与智能摄像头模组；一期可见光、850 nm 红外不启用；最终路线待真实饲养箱 72 h 实测后评审 | 2026-12-17 用户要求「思路打开」；现有软件只要求定时拍 JPEG、UTC 时间与设备身份；硬件选型不预先锁死 |
| 形态 | 外挂（夹在玻璃上），不做整箱 | 成本低，不改变用户现有饲养方式 |
| 核心算法 | 固定机位 + 每日对比 + 时序判断 | 不做单张照片识别（不可靠） |
| 产品切口收缩 | 从「提前 2–5 天预测」收缩为「识别蜕皮状态并提示」 | 预测需要个体周期基线，而蜕皮频率连公开资料都没有一致值（跨度 5 天到 2 个月）；状态识别能立刻做出可用产品，预测等真实数据积累后再上 |
| 状态识别架构 | 检测器出框 → 裁剪 → 独立分类器判状态 | 状态定义会反复改（二态 → 三态 → 可能分卡皮），捆进检测器则每改一次就要重训检测器；分开后检测器半年不用动 |
| 状态输出 | 四态：`normal` / `opaque` / `shedding` / `unknown` | 「已蜕完」不是视觉状态而是状态转换事件，由服务层推导；`unknown` 是服务层判定，模型不能直接输出 |
| 产品方向 | 软硬结合、软件先行（2026-12-16 用户重新明确）；硬件路线开放评估中，现有摄像头与手机是兼容 / 验证 / 辅助入口 | 2026-11-16「手机工具为主线」已被 2026-12-16 新指令覆盖；2026-12-17 进一步要求开放硬件路线 |
| App 技术栈 | React Native + TypeScript，后端沿用 FastAPI；现有固件为 ESP-IDF (C) 原型，正式硬件技术栈随 P47 实测确定 | 用户选定；硬件路线开放 |
| 第一版范围 | 只支持干燥型地栖守宫（豹纹、肥尾） | 饲养参数统一，先做深再扩展 |
| 名字 | shedguard | 曾考虑「守蜕」，因谐音 sorry 被否 |
| 技术分层 | 事实层（传感器/记录）→ 标准层（知识库）→ 判断层（AI+规则） | 灌知识用 RAG，不用微调 |
| 代码标准 | 商业级工程标准（分层、类型、测试、日志、错误契约、版本化迁移） | 项目要长期演进，底子在第一个模块就定下来 |

## 目录结构

```
shedguard/
├── AGENTS.md                 # AI 代理与接手者的操作手册（先读这个）
├── README.md                 # 产品介绍（对外）
├── docs/
│   ├── product.md            # 产品定位、MVP 边界、非目标、风险
│   ├── gecko-params.md       # 豹纹守宫参数表（已核实第一轮，每条带来源）
│   ├── shed-detection.md     # 蜕皮识别思路与验证方法
│   ├── data-survey.md        # 公开数据可获得性调研（结论：必须自采）
│   ├── data-search-2026-11-09.md # 全网搜索记录（417 张新图，蒙白仍为零）
│   ├── handoff.md            # 本文件
│   ├── plan.md               # 唯一权威计划（里程碑、当前主线、变更记录）
│   ├── git-flow.md           # 分支模型与发版/热修流程（2026-11-13 起用 git flow）
│   ├── migration-guide.md    # 换一台电脑继续开发的迁移方案（哪些入 Git、哪些要手动搬）
│   ├── lessons.md            # 踩坑与防复发清单（只记真实犯过的错）
│   ├── market-2026-11-16.md  # 需求与市场调研（含已验证/未验证标注与四条路线对比）
│   ├── contribution-setup.md # 数据贡献收件箱配置手册（私有 HF 数据集仓库 + token）
│   ├── roadmap.md            # 早期规划存档（2026-11-12 作废，勿据此开发）
│   └── specs/
│       ├── 2026-11-02-server-image-ingest-design.md   # 后端图片接入服务设计规格
│       ├── 2026-11-02-series-and-events-design.md     # 每日序列与蜕皮事件设计规格
│       ├── 2026-11-02-shed-detection-core-design.md   # 蜕皮识别三层架构（定位/信号/时序）
│       ├── 2026-11-02-shed-judgement-design.md        # 时序判定层（稳健 Z 分数与告警状态机）
│       ├── 2026-11-04-shedding-state-design.md        # 蜕皮状态识别（四态、事件推导、分类器接入）
│       ├── 2026-11-09-app-and-firmware-design.md      # App 与固件配套（六组新接口、App 界面、固件任务）
│       └── 2026-11-11-shedding-alert-pipeline-design.md # 蜕皮检测提醒链路（自动流水线、alert、Expo 推送、固件抓拍）
├── scripts/gitflow.ps1       # git flow 助手（feature / release / hotfix 起停）
├── .github/workflows/ci.yml  # GitHub Actions：ruff + mypy + 覆盖率（main / develop / PR）
├── .pre-commit-config.yaml   # 本地提交前钩子
├── data/
│   ├── raw/gecko1/           # Roboflow gecko_1 原始数据（1,163 张，不入库）
│   └── collected/            # 2026-11-09 全网搜索收集的新图（417 张，不入库）
├── ml/
│   ├── README.md                     # 两个模型的数据集构建、训练、产物与已知限制
│   ├── requirements.txt              # torch / torchvision / ultralytics（仅训练机）
│   ├── prepare_detection_dataset.py  # 分割标注 → 检测框，构建单类别数据集
│   ├── train_detector.py             # 训 YOLOv8n 并导出 ONNX
│   ├── build_state_dataset.py        # 按「有无蜕皮标注」裁剪出二态分类数据集
│   ├── train_state_classifier.py     # 训 resnet18/mobilenet 并导出 ONNX + labels.json
│   ├── datasets/gecko-det/           # 检测数据集（1,120 图 / 1,124 框，不入库）
│   └── datasets/gecko-state/         # 状态数据集（845 正常 / 275 蜕皮，不入库）
├── firmware/                 # ESP32-S3-EYE 固件（ESP-IDF v5.4.4：WiFi/NTP/相机/上传/补传，已编译未上板）
│   ├── main/                 # main.c + wifi/time_sync/camera/uploader/backlog + app_config.h
│   ├── partitions.csv        # 8MB 分区（含 storage SPIFFS 补传区）
│   └── sdkconfig.defaults    # esp32s3 + 8MB Octal PSRAM + 自定义分区表
├── server/                   # 后端服务（图片接入、分析、判定、状态识别、App 接口、提醒链路全部完成）
│   ├── README.md             # 运行、接口、配置与开发说明
│   ├── pyproject.toml        # 依赖、ruff、mypy、pytest、覆盖率配置
│   ├── alembic.ini           # 迁移配置
│   ├── requirements.lock     # 完整依赖锁定
│   ├── .env.example          # 配置样例
│   ├── src/shedguard_server/ # api、domain、services、infra、migrations
│   └── tests/                # unit 与 integration
└── app/                      # React Native App（Expo SDK 58，三 Tab + 首次向导 + 提醒链路 + 萌照已完成）
    ├── src/app/              # Expo Router：三 Tab + 首次向导 + 宠物表单 + 知识列表/详情 + 风险评估 + 提醒详情 + 萌照（详情/相册/设置）
    ├── src/components/       # ui.tsx 黏土风基础件 + PetForm + PetPicker
    ├── src/hooks/            # usePets / useShed / useKnowledge / useRisk / useAlerts / usePortraits（React Query）
    └── src/lib/              # theme / api / auth / serverUrl / deviceId / onboarding / resultCopy / types / dates
```

## 下一步（按顺序）

> 唯一权威计划见 [plan.md](plan.md)。本节与 plan.md 冲突时，**以 plan.md 为准**；计划有变先改 plan.md。

分阶段计划、依赖关系与验收标准见 `docs/plan.md`（唯一权威），这里只列最近几步：

- **P48-A / P48-B（已完成）**：v2 审计、`gecko-state-v4` 数据集（244 张）与人工整理清单已落盘（`docs/specs/2026-12-18-dataset-v4-design.md`、`data/state-dataset-v4-curation.csv`）。
- **P48-C（当前，待用户真实样本确认）**：用临时检测页实拍验证 `gecko-state-v4b`（v4 干净测试集 0.8611，同集 v2 0.7222；默认部署仍为 v2）；确认后决定是否把 `SHEDGUARD_STATE_MODEL` 切到 v4b。
- **P48-D（下一步，需用户数据）**：收集带真值标签的真实饲养箱照片（正常 / 正在蜕皮 / 蒙白 / 看不清原因），建立真实机位测试集并微调；在此之前不宣称真实准确率达标。
- **P47-B（等待用户确认预算档位）**：按规格 §6 走京东采购验证套件（优先京东自营 / 品牌官方旗舰店，推荐 A + B + D），完成 RTSP 摄像头接入、ESP32-S3 上板与（可选）Pi 画质对照，在同一饲养箱跑 72 h 对比并写报告；同时产出第一段真实连续数据。
- **P47-C**：根据实测锁定正式硬件方向，再写逐设备身份、配网、OTA 等协议规格。
- **之后**：P41 工程可靠性、P42 App 体验收口、P43 模型与数据治理；P46-C 响应式截图与真机、P18 推送、P20 真机自测、P11 上板、P12 真实连续数据、Debian 服务器实跑仍各自待验收。

以下为历史步骤（编号保留，不再重排）：

1. ~~后端图片接收服务（Phase 0–1）~~ —— 已完成：M1 骨架、M2 图片接入、M3 每日序列与蜕皮事件、M5 信号层
2. ~~M4 定位模型训练~~ —— 已完成：测试集 mAP50 0.902，ONNX 已接入服务端并验证
3. ~~M6 时序判定层~~ —— 已完成：`GET /api/v1/series/{device_id}/signals`，稳健 Z 分数 + 四状态机
4. ~~M7 蜕皮状态识别~~ —— 已完成：检测 → 裁剪 → 分类，二态模型（`normal` / `shedding`）准确率 0.911，服务端四层打通
5. ~~导出 Roboflow `capstone-habql/gecko_1`~~ —— 已完成，落在 `data/raw/gecko1/`
6. ~~M8 App 配套后端接口~~ —— 已完成：宠物/日志/预测/拍照查验/知识库/风险评估六组，319 测试全绿，真机冒烟通过（见规格第 10 节实现记录）
7. ~~M9 App 骨架~~ —— 已完成（`9c3458c`）：Expo SDK 58 + Expo Router + React Query，四 Tab 导航、`apiFetch` 网络层（对齐后端错误契约）、设置屏（服务器地址保存/测试连接 + 宠物 CRUD）完整实现，`tsc --noEmit` 与 `eslint` 全绿
8. ~~App 逐屏补功能~~ —— 已完成（M10）：拍照查验（expo-image-picker → `check-photo` 接口 → 结果卡片，四态徽章 + 概率条 + 护理建议）、蜕皮日志（预测窗口卡片 + 记录时间线 + 添加/标记完成/删除 + 风险评估入口）、知识（六话题列表 + 详情页）、卡皮风险（六题问卷 → 评分分级 + 就医警示）；`tsc --noEmit` 与 `eslint` 全绿，Expo Web 预览逐屏截图验证通过
9. ~~ESP-IDF 固件骨架（Phase 3 一期）~~ —— 已完成：`firmware/` 下 ESP-IDF v5.4.4 工程，WiFi STA 自动重连 → SNTP 对时 → 08:00–20:00 每 30 分钟抓拍 VGA JPEG（板载 OV2640）→ multipart `POST /api/v1/images`（`X-Device-Id`/`X-Captured-At`）→ 失败入 SPIFFS 队列（≤7 张）每分钟补传；`idf.py build` 通过（约 1.06 MB，app 分区 75% 空闲）。**未上板实测**，上板后需验相机/窗口/补传。规格见 `docs/specs/2026-11-11-shedding-alert-pipeline-design.md` §4
10. ~~人工复核 `data/collected/` 的新图并重训~~ —— 已完成（2026-11-11）：343 张落盘图经裁剪+聚类 325 簇，人工只留 88 张干净豹纹守宫图（normal 68 + shedding 20），并入 train 重训出 `gecko-state-v2`，留出测试集 0.9107 → 0.9286。多数网络图是别的物种/皮屑特写/远景，可用量很低；蒙白仍为零
11. **补蒙白样本** —— 现有公开数据里蒙白图是零，三态跑不起来。App 上线后靠用户拍照积累，或后续自采
12. ~~知识库核实（Phase 9）~~ —— 第一轮已完成：全部条目换成带来源的值，修正 8 处错误（最要紧的是「需要 UVB」「日常湿度 30–40%」「蜕皮频率无一致来源」）。剩余 5 项需真实个体数据
13. ~~M11 蜕皮检测提醒链路（服务端一期）~~ —— 已完成：上传后自动跑指标+状态，状态跃迁生成 alert 并 Expo 推送；新增 devices/alerts 四个接口与迁移 0006，339 测试 / 覆盖率 95.97% 全绿，真机冒烟通过（见规格 §15）
14. ~~M12 App 接入提醒链路~~ —— 已完成：日志屏删预测卡片、顶部加蜕皮提醒横幅（拉 `GET /api/v1/alerts`，未读红点，点开进详情页看抓拍原图并自动标已读）；`expo-notifications` 注册 token 并 `POST /api/v1/devices`，收到推送即刷新提醒列表；设置屏新增「摄像头与提醒」卡片（设备编号 + 绑定宠物 + 保存并启用通知）。`tsc`/`eslint` 全绿，Expo Web 逐屏截图验证通过
15. **固件上板联调** —— 手边无实物；上板后验相机出图、白天窗口、SPIFFS 补传，并与服务端真实端点对接
16. ~~P16 鉴权与多用户隔离~~ —— 已完成（2026-11-12）：匿名账号令牌（`POST /api/v1/users/anonymous` + Bearer，服务端只存 sha256）、`pets.owner_id` 按用户隔离（非本人资源返回 404）、固件上传走 `X-Device-Token`；迁移 0007；App 加 `lib/auth.ts`（401 自动清 token 重注册）与设置页「身份」卡片。353 测试 / 覆盖率 95.81% / ruff+mypy 全绿；在已有历史数据的库上验证过迁移回填（历史宠物归 `legacy`）
17. ~~P17 掉线与无检出兜底提醒~~ —— 见第 18 项
18. ~~P17 设备健康兜底提醒~~ —— 已完成（2026-11-12）：新增 `device_silent` / `no_detection` 两类提醒，后台每 10 分钟扫描已注册设备（活跃时段内静默 6 小时、连续 5 次未检出）；`AlertService.create_alert` 通用化并支持按 kind 推送；App 日志横幅与详情页按 kind 显示。365 测试 / 覆盖率 95.94% / ruff+mypy 全绿
19. ~~P19 CI 版本验证~~ —— 已完成（2026-11-12）：根因是 `requirements.lock` 从本地 Python 3.14 freeze 出的合成版本（如 `numpy==2.5.4`）在公开 PyPI 并不存在；CI 改为 `pip install -e ".[dev]"` 按 `pyproject.toml` 区间解析，`requirements.lock` 仅作本地复现记录；已实测 cp312 / cp313 的 linux 轮子齐全（numpy 2.2.6、opencv-python-headless 5.0.0.93、onnxruntime 1.31.1）
20. **P18 推送真链路** —— 当前主线（需一台真手机）：仓库侧已就绪（`app/eas.json`、`expo-dev-client`、Android 明文流量开关、`docs/push-setup.md` 手册）。待你在自己机器上 `eas login` + `eas init` + `eas build -p android --profile development`，装到手机后在设置页点「保存并开启通知」，再按手册第 5 节验证真实推送；随后 P20 真机自测
21. ~~P21 App 新手向交互重做~~ —— 已完成（2026-11-12）：三步向导（欢迎 → 起名字 → 开始，可跳过）、四 Tab 降为三 Tab（拍照 / 蜕皮记录 / 我的）、拍照页只留 200px 圆形大按钮 + 一句提示、结果页只显示「结论 + 建议 + 两个按钮」（置信度与概率收进折叠的「看看更多细节」）、知识页从 Tab 移到「我的 → 蜕皮知识」、服务器地址与身份重置收进折叠的「高级设置」。`tsc`/`eslint` 全绿，430×932 逐屏截图核对通过。规格见 `docs/specs/2026-11-12-novice-ux-redesign.md`
22. ~~P22 鲁棒性测试与阈值标定~~ —— 已完成（2026-11-13）：`ml/eval_robustness.py` 21 档退化 × 461 张图 = 9681 次推理，报告 `docs/robustness-2026-11-13.md`。组合退化下 valid 蜕皮召回 0.9231 → 0.6374、离焦（核 7）只剩 0.3626；模糊越重平均置信度反而越高（0.9557 → 0.9770），证明抬 `state_min_confidence` 无法提升召回。未改默认阈值，阈值语义列为待真机数据决定
23. ~~P23 照片保留策略~~ —— 已完成（2026-11-13）：`SHEDGUARD_IMAGE_RETENTION_DAYS`（默认 0 永久保留）；开启后按拍摄时间清理，先删文件再删行、连带清 `frame_metrics`/`shedding_states`、提醒只解除图片引用；lifespan 每 6 小时跑一次
24. ~~P24 请求速率限制~~ —— 已完成（2026-11-13）：`SHEDGUARD_RATE_LIMIT_PER_MINUTE`（默认 0 关闭）+ `RATE_LIMIT_BURST`；内存令牌桶按 IP + 令牌摘要分桶，旧 key 定期清扫，健康检查与文档豁免，超限 429 `RATE_LIMITED`。服务端 400 测试 / 覆盖率 95.29% / ruff+mypy 全绿
25. ~~P25 每日萌照（近景优先选片）~~ —— 已完成（2026-11-13）：`domain/portrait.py` 选片打分 + `services/portraits.py` 槽位生成 + `api/routes/portraits.py` 五类端点 + 迁移 `0008_portraits`（三张表）+ 6 项 `SHEDGUARD_PORTRAIT_*`；App 首页萌照卡、相册、详情反馈、设置页。服务端 **440 测试 / 覆盖率 95.15%**，App tsc+eslint 全绿，Expo Web 四屏截图核对通过。**下一步只剩 P26（偏好打分器，等反馈数据）、P27（头部特写检测，等标注）、P28（环境控制，等路线决策）与需要实物/真机的 P11/P12/P18/P20**

26. ~~P29 数据贡献（用户自愿分享照片）~~ —— 已完成（2026-11-16）：`domain/contribution.py` 路径与元数据白名单 + `infra/contribution_upload.py`（`ContributionUploader` Protocol / `HuggingFaceUploader` / `NoopUploader`）+ `services/contributions.py`（入队、上传、撤回、打包）+ `api/routes/contributions.py` 8 个端点 + 迁移 `0009_contributions`（三张表）+ 9 项 `SHEDGUARD_CONTRIBUTION_*`；App `/contribution` 页与「我的」入口。服务端 **480 测试 / 覆盖率 94.06%**。唯一未验证：真收件箱未建，需按 `docs/contribution-setup.md` 建私有 HF 数据集仓库与 fine-grained token 后跑一次真上传。
27. ~~P30 摄像头接入层~~ —— 已完成（2026-11-16）：RTSP/萤石云适配器、抓帧硬超时、凭据加密、6 接口、App 两页；520 测试 / 93.14%。
28. **P31 需求验证（当前主线，阻塞于真摄像头与用户）** —— 用 P30 接 20–30 个真实用户跑 2–4 周，验证「蜕皮提醒是否真被需要」与真实准确率。

29. ~~P32 App 视觉重做~~ —— 已完成（2026-11-18）：`src/lib/theme.ts` 重写为令牌制（21 色 + 8pt 间距 + 8 级字号 + 2 档阴影 + 5 档圆角 + `hairline`），`src/components/ui.tsx` 重写并新增 `ListRow`/`Badge`/`Divider`，**14 个页面全部从字面量迁到令牌**、3px 粗边统一为 1px 细边、`PageHeader` 与 Stack 标题重复的四处已删。App `tsc --noEmit` + `eslint .` 全绿，11 屏 430×932 截图逐张核对通过。设计方向来自 `ui-ux-pro-max`（Minimalism & Swiss）；Sleek（`design-mobile-apps`）因免费账号已有活跃 key 无法授权，改为按判据手工重做。**未在真机验证。**

30. ~~P33 公网可达的一体化服务（A 包：能被打开）~~ —— 已完成（2026-11-19）。**这是「先把软件做通」三段路里的第一段**（用户 2026-11-19 明确「硬件留到后面，因为现在还没有硬件」）。四件事：①**服务端自己托管前端**——`app.py` 在所有 API 路由之后注册兜底路由 `GET /{full_path:path}`，`api/`、`docs`、`redoc`、`openapi.json`、`healthz`、`readyz` 一律不接管，命中真实文件返回文件（`assets/` 与 `_expo/` 走 `public, max-age=31536000, immutable`），否则回 `index.html` 交给前端路由；`is_relative_to` 防目录穿越；`config.py` 新增 `web_dir`（58 → **59** 项，留空探测仓库内 `app/dist`，不存在则不挂载）。②**App 自动推断地址**——新增 `app/src/lib/serverUrlInfer.ts` 纯函数（显式 `EXPO_PUBLIC_SERVER_URL` 优先 → Web 端取 `window.location.origin` 但排除 Metro/Expo 开发端口 `8081`/`19000`/`19006` 等 → 原生仍空），`serverUrl.ts` 改用它，**用户不再需要手填服务器地址**。③**构建与启动**——`app/package.json` 加 `build:web`（`expo export --platform web`，产物 `app/dist` 约 1.9 MB / 43 文件）、`typecheck`、`test`；`scripts/` 新增 `tunnel.ps1`、`serve-public.ps1`、`tunnel-lib.ps1`、`fetch_cloudflared.py`、`spawn_bg.py` 与两个 `.cmd` 包装。④**手册** `docs/public-demo.md`。
    - **质量门**：服务端 523 → **536 测试**（新增 `tests/integration/test_web_hosting.py` 13 个用例）/ 覆盖率 **93.69%** / `ruff` 全绿 / `mypy` **139 文件** Success；App `tsc --noEmit` + `eslint .` 全绿 + 地址推断 7 个用例全过。
    - **端到端实测（本机对公网网址，10 项全过）**：`https://<随机>.trycloudflare.com` 首页返回前端、`/log` 回落 index、`_expo` 打包脚本长缓存、能建匿名身份（201）、业务接口可用、未知 API 仍 JSON 404、`/docs` 没被吞。
    - **验收中修掉的真 bug**：`_web_cache_header` 原先只认 `assets/`，而 `expo export` 的实际产物目录是 **`_expo/`** → 首屏 JS 拿到 `no-cache`。改为 `WEB_HASHED_DIRS = (WEB_ASSET_DIR, WEB_EXPO_DIR)` 后修复，并补两个缓存用例。
    - **顺带修掉一个测试脆弱点**：`tests/integration/test_health.py` 的 `_client` 原本不指定 `web_dir`，一旦本地构建过 `app/dist`，未知路径会回落到 `index.html`（200）而不是 JSON 404 → 现在显式指向不存在的目录。
    - **两条环境坑（已写进 `docs/lessons.md` 待补）**：`Start-Process` 因本机 `HTTPS_PROXY`/`https_proxy` 重名抛「已添加项」异常（连 `cloudflared --version` 都起不来）→ 改用 `scripts/spawn_bg.py`（`subprocess.Popen` + `DETACHED_PROCESS`）；`Invoke-WebRequest`/`Invoke-RestMethod` 对本机 HTTP 端口报「无法连接到远程服务器」而 Python `urllib` 正常 → **验 HTTP 一律用 venv 的 python 写探针**。
    - **仍未验证**：真机（手机关 Wi-Fi 用流量）走一遍。手册 `docs/public-demo.md` §8 有验收清单。

31. ~~P34 App 视觉重做（纸感极简）~~ —— 已完成（2026-11-25）。用户第二次否掉界面（「现在的 app 做的太丑了，搭配和配色都重做」），P32 的暖橙 + 奶油底被判为「未完成的 Demo」。
    - **选型方式**：先渲染三版真实尺寸首页 mock（`a` 苔藓绿 / `b` 墨黑琥珀 / `c` 纸感极简，390×844 @2x）让用户三选一，用户选 **c 纸感极简**，避免又做一版他不喜欢的方向。
    - **令牌层**（`app/src/lib/theme.ts` 整文件重写）：纸白 `background #FBF9F6`、近黑 `foreground #14140F`、纸线 `divider #E9E4DA` / `border #E4DFD5`、唯一彩色琥珀 `accent #C08A45`、灰阶三档 `mutedForeground #7A766E` / `faintForeground #9A968E` / `ghostForeground #A8A49C`；`radius` 加 `xs 2`（方形标记）；`space` 加 `xxs 2` 与 `huge 48`；`type` 抬到 `display 33/40`、`title 24/32`、`body 15/24`；**`shadow.card` 改为全透明**（保留键名），`shadow.raised` 只给首页 172px 大圆按钮。
    - **组件层**（`app/src/components/ui.tsx` 重写，约 570 行）：新增 `BrandBar`（顶部 `SHEDGUARD` 小字 + 右侧头像位）、`Eyebrow`（大写 + 2px 字距的分组标题，`SectionTitle` 保留为别名）、`Marker`（8px 琥珀方形）、`IconButton`（纸线胶囊 + 图标）、`TextLink`（下划线轻操作）、`Toggle`（统一开关）；`Card` 默认 `plain` = 无边框无阴影，`soft` 浅灰填充、`outline` 才用纸线；`Field` 改**下划线输入**；`Badge` 改细边胶囊 + 透明底；`EmptyState` 改左对齐 + 琥珀短横。
    - **页面层**：全部 14 个页面 + `PetForm`/`PetPicker` 重做（`(tabs)/index|log|settings|_layout`、`welcome`、`cameras`、`camera-new`、`contribution`、`portraits`、`portrait-settings`、`risk`、`knowledge`、`pet/new`、`alert/[id]`、`pet/[id]`、`portrait/[id]`、`topic/[slug]`）。
    - **修掉三个真问题**：①首页提醒卡读了 `AlertItem` 上不存在的 `read` 字段（实际是 `read_at_utc`），未读提醒永远不显示；②**react-native-web 的 `Switch` 开启态滑块只认 `activeThumbColor`（默认青色 `#009688`），`thumbColor` 只在关闭态生效** → 抽成 `Toggle` 统一处理，否则每个页面各写一遍、各漏一处；③禁用态主按钮原先只降 `opacity`（灰底白字看不清），改成浅底 + 纸线 + 深灰字。
    - **验收**：12 屏 + 3 个动态路由用无头 Chrome 500×1000 截图逐张核对；`npx tsc --noEmit` 与 `npx eslint .` 全绿；`app/README.md` 的「视觉规范」节按新方向整节重写。
    - **仍未做**：真机验收（截图是 Chrome 里的 Expo Web，不是手机上）。

32. ~~P35 输入质量门（C 包「别瞎说话」）~~ —— 已完成（2026-11-25）。规格 `docs/specs/2026-11-25-input-quality-gate-design.md`。
    - **要解决的问题**：P22 实测「越糊越自信」——重模糊下蜕皮召回从 0.9231 掉到 0.3626，而平均置信度反而从 0.9557 升到 0.9770。抬 `state_min_confidence` 拦不住这种「确定的错」。
    - **四条门**（指标统一在「检测框外扩 8% 后缩放到 224×224」上算，与分类器输入一致）：`sharpness < 25.0`（灰度拉普拉斯方差）→ `too_blurry`；`lightness < 18.0`（CIE L\* 均值）→ `too_dark`；`saturated > 0.20`（任一通道 ≥250 的像素占比）→ `overexposed`；`detection is None` → `no_subject`。顺序「太糊 → 太暗 → 过曝」，命中即返回。
    - **阈值怎么来的（不是拍脑袋）**：`D:\Harbor\01_Core\shedguard\.tmp\quality_probe2.py` 在 `ml/datasets/gecko-state-v2/valid` 的 349 张图上跑 9 档退化（baseline / blur-3/5/7 / bright-0.6 / bright-1.2 / glare-strong / combo / frame-640）× 真检测器 + 真分类器，产生 **3141 行逐行记录**（`quality_rows.jsonl`），再扫一遍阈值。**砍掉了「主体占比」门**——检测器会把框撑满画面，baseline p05 已 0.549，任何退化档几乎不变，无判别力；**过曝指标从「L\*≥80 占比」换成「近白像素占比」**——浅色品系大片高亮，前者 baseline max 0.619 会把好图误杀。
    - **最重要的一条结论：门不会提高模型准确率**。按档比较「被门拒掉」与「通过门」两组的模型错误率，多数档位被拒组反而更低（blur-7 被拒 11.6% vs 通过 21.2%；combo 4.5% vs 11.5%）——因为糊图让模型塌缩到预测 `normal`，而 `normal` 占数据 74%。**所以它的定位是「在无法可靠判断时拒绝发言」，不是「筛出更准的子集」**，验收必须写成行为断言（纯色块→too_blurry、棋盘格→通过、门关时行为不变）。
    - **实现**：新增 `server/src/shedguard_server/domain/quality.py`（`QualityReason` / `QualityMetrics` / `QualityVerdict` / `measure_quality` / `evaluate_quality`）；`services/shedding.py` 的 `SheddingService` 加 5 个质量参数与 `_check_quality`，`STATE_VERSION` 从 `"1"` 改 **`"2"`**（旧缓存重算）；`config.py` 加 5 项（`quality_gate_enabled` 默认 **false**、`quality_min_sharpness 25.0`、`quality_min_lightness 18.0`、`quality_max_saturated 0.20`、`quality_measure_size 224`）；迁移 `0011_shedding_quality.py` 加 `quality_reason VARCHAR(16) NULL`；`PetCheckResult` 与 `check-photo` 响应加 `quality_reason`，`ADVICE_BY_QUALITY` 四条人话建议；App `app/src/lib/resultCopy.ts` 的 `resultCopy(state, qualityReason?)` 与 `app/src/lib/types.ts` 的 `QualityReason`。
    - **默认关闭的理由**：现有测试里 10 多个文件用纯色块当上传图，实测纯色块经 JPEG 往返后 `sharpness = 0.00`，任何清晰度门都会把它们全拒，测编排的用例会集体失真。沿用 P23/P24 的做法：代码默认关，`.env.example` 与演示脚本显式开。本机 `server/.env` 已设 `SHEDGUARD_QUALITY_GATE_ENABLED=true`，启动日志会打印「输入质量门已启用/未启用」。
    - **质量门**：服务端 536 → **553 测试**（新增 `tests/unit/test_quality_domain.py` 7 个 + `tests/integration/test_quality_gate.py` 10 个）/ 覆盖率 **93.44%** / `ruff` 全绿 / `mypy` **145 文件** Success；App `tsc`/`eslint` 全绿。
    - **端到端实测（2026-11-27，真服务 + 真模型 + 真接口）**：`SHEDGUARD_QUALITY_GATE_ENABLED=true` 起在 8011，启动日志确认「输入质量门已启用 sharpness>=25.0 lightness>=18.0 saturated<=0.2」，迁移 `0010 -> 0011` 自动跑过。用 `.tmp/e2e_quality.py` 对六张图调 `check-photo`：干净褪皮图 → `shedding`（无 reason，正确）；没有守宫的噪点图 → `unknown` + `no_subject` + 「画面里没找到守宫。把它放进取景框，拍全身再试一次。」（正确）；**但 blur-7 的糊图被放行并判成 `normal`**——那张图还留着纹理，清晰度刚好卡在 25 之上。回头统计全量：blur-7 下门放行 99/349，其中 **20 张把蜕皮判成别的**（表见规格 §5.1）。这不是 bug，是阈值的取舍：T=40 可降到 14（干净图多拒 4 张），T=65 降到 9（多拒 38 张），默认取 25 是「宁可少拒好图」。
    - **审查抓到的真 bug（已修，`70d90a0`）**：判定缓存原来只比 `state_version` 与 `classifier_name`，不含质量门的开关与阈值；而 `ingest` 按 SHA-256 去重会复用同一个 `image_id`。于是「开着门拍糊了 → 关掉门 → 再拍同一张」会原样拿回 `unknown/too_blurry`，App 一直显示「这张有点糊」「先重拍」。修法是把「版本 + 门开关 + 三条阈值 + 测量边长 + 置信度门 + 裁剪外扩」压成指纹存进新列 `pipeline_signature`（迁移 `0012`），缓存命中要求指纹一致，旧行为 NULL → 一律重算。
    - **仍未验证**：阈值全部来自网图 + 合成退化，**没有一张真实饲养箱照片**。真实玻璃反光、夜间补光、守宫缩角落可能让指标整体偏移，需用 `ml/eval_quality_gate.py` 对真实数据重标（已记入 `docs/plan.md` §7）。
    - **下一步**：P37 视觉层级重构（阶段一已完成，见第 33 条）；B 包「能装进手机」（`eas init` → APK → 真机自测）仍需用户登 Expo 账号，暂缓。

33. ~~P37 视觉层级重构（阶段一：令牌 + 三主屏）~~ —— 已完成（2026-11-27），等用户看图确认后再铺剩余 11 屏。
    - **用户给的四条原则**（这是他第四次提界面问题，前三次是「丑」「复杂」「太丑」，这次是可度量的）：一二级文字排版、文字的淡化与弱化、视觉主次、留白区。
    - **根因不是配色，是令牌粒度**：`type.bodySm`（13.5/21）一个字号同时当副标题、段落说明、列表副文案、表单提示四种角色；三档灰 `#7A766E` / `#9A968E` / `#A8A49C` 相邻只差 `0x08`，手机上分不出梯度；组内与组外间距都是 16。
    - **改法**：①字号收敛为**九档、一档一角色**——`display 33` / `title 24` / `heading 17` / `body 15` / **`note` 14/22（新）** / **`hint` 12.5/18（新）** / `caption 12/18`（只做标签）/ `label 11` / `button 15`；`bodySm` 变成 `note` 的别名，保证旧页面不改也能编译。②灰阶重排为 `#5F5B54`（说明）/ `#8A857C`（辅助）/ `#B5B0A6`（占位）。③新增 `space.tight = 12`（组内）与 `space.group = 40`（组间），封装 `Group` 组件——它自己只加 `marginTop: 16`，与 `Screen` 的 24 基础间距叠成实际 40，避免变成 64。④新增语义组件 `Note` / `Hint`，页面不再自写字号。
    - **三屏重排**：首页只留一个 display 标题、两行提示合成一行挪到圆钮上方（圆钮上下各 32）、「上一次」用 `Group` 拉开；记录页三层不同字号（日期 `hint` / 状态 `Badge` / 备注 `note`）；我的页改 `Group` 分组、每行只两级文字、采集器编号下沉进「高级设置」。
    - **顺手修的**：`ListRow` 主标签原为 `fontSize: 16`（越出九档）→ `body` 600；`rowHint` 用的灰与 `<Hint>` 不一致 → 统一 `faintForeground`；Tab 未选中色 `ghostForeground` 在纸底上只有 2.0:1 → 换 `faintForeground`（3.3:1）。
    - **验收**：`tsc --noEmit` 与 `eslint .` 均 `EXIT=0`；三屏 500×1000 无头 Chrome 截图逐张核对（旧的留在 `.tmp/self/`，新的在 `.tmp/self2/`）；页面内 `fontSize` 字面量清零，Tab 栏与品牌行改用 `...type.label`。
    - **仍未做**：真机验收（截图是 Chrome 的 Expo Web）；剩余 11 个页面仍用旧令牌刻度（能编译、但与三屏的层级不一致），等用户确认方向后统一铺开。

> 为什么先后端：固件的上传目标必须先存在。否则板子写完了也没有真实端点可发，联调只能对着假想端点做，问题会一直拖到集成时才暴露。

## 环境注意

- 这台机器的 Git 自带 `sh.exe` 在沙箱里起不来，推送前需要先跑：
  ```powershell
  $env:GIT_SSH = "C:/windows/System32/OpenSSH/ssh.exe"
  $env:GIT_SSH_VARIANT = "ssh"
  ```
- 远端：`git@github.com:linzizhen/shedguard.git`
- 本机没有可用的全局 `python` 命令（只有 Microsoft Store 占位别名），执行 Python 相关命令需显式指定解释器。
- 显卡是 RTX 5070（12 GB，compute capability 12.0）。**PyPI 上的 Windows `torch` 是纯 CPU 版**，训练必须从 PyTorch 官方源装 CUDA 版：`--index-url https://download.pytorch.org/whl/cu130`，且要显式写 `torch==2.14.1+cu130`（该通道最高只到 2.14.1，不写版本号 pip 会认为已装的 2.15.0 更新而跳过）。
- **YOLO 训练必须以完整权限运行**：`ultralytics` 在扫标签缓存与建 DataLoader 时用 `multiprocessing` 创建命名管道，沙箱 `workspace-write` 模式报 `PermissionError: [WinError 5]`。
- 训练前把缓存目录指向仓库内：`$env:MPLCONFIGDIR=".tmp\mpl"`（默认写 `C:\Users\...\.matplotlib`，沙箱只读）、`$env:YOLO_CONFIG_DIR=".tmp\ultralytics"`、`$env:TORCH_HOME=".tmp\torch"`。
- **torch 2.14 的 ONNX 导出需要 `onnxscript`**，缺了直接 `ModuleNotFoundError`；且它会把权重写成同名的 `.onnx.data` 并在临时目录 `rmdir`，沙箱下报 `PermissionError: [WinError 5]`。所以导出类训练命令要加完整权限，并让脚本把外部权重内联回单文件。
- **启动服务用 `python -m shedguard_server`，不是 `uvicorn shedguard_server.app:app`**——模块里只有 `create_app` 工厂，没有模块级 `app`。需要 `$env:PYTHONPATH="D:\Harbor\01_Core\shedguard\server\src"`。
- `pytest -q` 的最终统计行在 PowerShell 管道里会丢，要拿准确数字用 `pytest --junitxml=<file>` 再读 XML。
- 含中文的源文件不能用 `Get-Content -Raw` / `Set-Content` 管道改写（默认按 GBK 解码，写回即乱码），一律用编辑工具。
- 机器上设了指向 `127.0.0.1:7897` 的 `HTTP_PROXY`/`HTTPS_PROXY`，但代理常没在跑。所有 `pip` 与 `httpx` 命令前要清空这些变量，`httpx` 还要 `trust_env=False`。
- **PowerShell 的 `Start-Process` 在本机起不来任何子进程**：环境里同时存在 `HTTPS_PROXY` 与 `https_proxy`（`NO_PROXY`/`no_proxy` 同理），`Start-Process` 复制环境字典时抛「已添加项。字典中的关键字:“https_proxy”所添加的关键字:“HTTPS_PROXY”」，连 `cloudflared --version` 都失败。改用 `scripts/spawn_bg.py`（`subprocess.Popen` + `DETACHED_PROCESS`）。
- **`Invoke-WebRequest` / `Invoke-RestMethod` 对本机 HTTP 端口不可靠**：实测对 `http://127.0.0.1:8010/healthz` 报「无法连接到远程服务器」，而同一时刻 Python `urllib` 正常返回 200。验 HTTP 一律用 venv 的 python 写探针（探针里设 `$env:PYTHONIOENCODING='utf-8'`，否则中文 JSON 在控制台是乱码）。
- `scripts/*.ps1` 必须存成 **UTF-8 带 BOM**（否则 PowerShell 5.1 按 GBK 解码报 `Unexpected token`），`scripts/*.cmd` 必须**纯 ASCII**（写中文报 `'…' is not recognized`）。`edit` 工具会掉 BOM，改完用 `[System.IO.File]::WriteAllText($p, $t, (New-Object System.Text.UTF8Encoding($true)))` 补回。
- **ESP-IDF 固件构建**：本机 ESP-IDF v5.4.4 在 `C:\Espressif\frameworks\esp-idf-v5.4.4`，python 在 `C:\Espressif\python_env\idf5.4_py3.11_env\Scripts`，git 在 `C:\Espressif\tools\idf-git\2.44.0\cmd`。PowerShell 执行策略挡 `export.ps1`，且 `export.bat` 找不到 python（本机无全局 python）——要先把上面 python/git 目录加进 `PATH` 再 `call export.bat`。`.tmp/idf.bat` 是现成的封装：`cmd /c "D:\Harbor\01_Core\shedguard\.tmp\idf.bat idf.py build"`。首次 `set-target` 会从组件注册表下载 `esp32-camera`，构建必须在完整权限（danger-full-access）下跑，因为它要写 `C:\Espressif`。

## 待确认

- [x] ~~是否先买一只豹纹守宫~~ —— 已定：不买，先用公开数据与手机自采起步
- [x] ~~数据自采的机位与频次（手机临时机位）~~ —— 已被 m04706 决策取代：不自采，App 拍照查验是数据入口，靠使用积累
- [x] ~~后端规格的三个技术决策~~ —— 已定：FastAPI + SQLAlchemy + Alembic、`/api/v1`、默认监听 `127.0.0.1`
- [x] ~~开发阶段先做固件还是先做后端图像分析~~ —— 已定：先后端接收端点
- [x] ~~是否注册 Roboflow 账号导出 `capstone-habql/gecko_1`~~ —— 已定：已导出并评估，只用作定位训练集
- [ ] 判定层的阈值怎么校准 —— 当前 `z ≥ 2.0`、连续 2 天、每天 ≥2 指标全是拍的，没有一条真实蜕皮序列可验证。等 Phase 2 采到数据后回头调参，这是项目当前最大的技术风险
- [ ] 蒙白数据从哪来 —— 公开数据里一张蒙白图都没有，现在只能跑二态。2026-11-09 全网搜索（`docs/data-search-2026-11-09.md`）从 B 站/搜狗图片/iNaturalist 收了 417 张候选图，可能有零星蒙白，但量级远不够训练。产品真正值钱的是蒙白预警（皮还完整、加湿还来得及），而「正在蜕皮」已经晚了。只能靠自采
- [ ] 个体校准（个性化模型）要不要做 —— 用户方向（m07232）：**不要求用户拍几十张**，而是靠饲养箱摄像头每 30 分钟自动抓拍、持续累积该个体的样本，用户只在必要时少量补拍。技术依据：CLIP 特征 + 每类 20 张原型分类器已到 0.834 准确率 / 0.90 蜕皮召回（见 `docs/spike-zeroshot.md`）。等真机跑起来、有真实累积样本后再决定是否写进正式规格（会牵动 App 设置流程与隐私设计）
- [ ] **项目走哪条路线：整机 / 纯软件 / 成品摄像头 + 软件层 / 与厂商合作**（m11250 引出，最高优先级）—— 调研结论见 `docs/market-2026-11-16.md`：成本不是主要障碍，不可控的是退货率 3–5 倍、3C 验厂 3–6 个月、以及「蜕皮提醒一年只用 6–10 次」的需求假设未被验证。**决定前不要开工新主线**；若改走「成品摄像头 + 软件层」，P11 固件上板与 P12 真实数据采集要重定目标，P28 环境控制一并重估
