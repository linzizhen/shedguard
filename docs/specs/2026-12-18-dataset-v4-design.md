# P48 蜕皮识别数据集重整理与 v4 设计

- 日期：2026-12-18
- 状态：P48-A 审计完成；P48-B 数据集 v4 已产出；P48-C 候选模型 `gecko-state-v4b` 已产出并评估，待用户真实样本确认后再决定是否替换默认部署
- 权威计划：`../plan.md` §3、§4、§6
- 触发：用户 2026-12-18 在临时检测网页实测后指出「识别蜕皮准确率不行，需要重新整理一下数据集」
- 保留边界：不删除 `data/raw/gecko1/`、`data/collected/`、`data/collected_crops/review.csv` 等 L1 资产；不覆盖 v1 / v2 / v3 历史数据集；不直接替换默认部署模型，先产出并评估候选模型

## 1. 目标与非目标

### 1.1 目标

1. 用真实审计数据说明当前 `gecko-state-v2` 为什么在真实 / 随机图片上不可靠：重复泄漏、标签噪声、物种混杂、域偏差与模型误判结构。
2. 产出一个可重建、可追溯的干净目标物种数据集 `gecko-state-v4`：豹纹 / 肥尾守宫、二态（`normal` / `shedding`）、无跨划分近重复、无病伤图、无无关物种。
3. 用同一训练配置重训候选分类器，在 v4 干净测试集、v2 兼容测试集及用户测试图上与 v2 对比，给出是否切换与后续数据需求建议。

### 1.2 非目标

- 不伪造真实饲养箱数据，不把网络图重整理当成真实场景验收。
- 不新增 `opaque`（蒙白）类：真实标注样本仍为零，继续单列待数据。
- 不删除或修改 L1 原始图片与既有 `review.csv`；不修改服务端接口与质量门阈值（本次只在需要时说明质量门对白底图的影响）。
- 不凭 3 张用户测试图直接改生产默认模型；候选模型需用户真实样本进一步确认。

## 2. P48-A 审计发现（2026-12-18）

### 2.1 规模与划分

`gecko-state-v2` 共 1208 张：train 575 normal / 172 shedding，valid 258 / 91，test 80 / 32。测试集 shedding 仅 32 张，真实饲养箱数据为 0。

### 2.2 重复与跨划分泄漏

| 检查 | 结果 |
|---|---|
| 精确重复（SHA-256） | 8 组 16 张，其中 3 组跨 split |
| Roboflow 同源文件名（去掉 `.rf.<hash>` 后相同） | 27 组 54 张，其中 9 组跨 split |
| dHash Hamming ≤ 6 | 32 对；16 对跨 split；无标签冲突 |
| dHash Hamming ≤ 8 | 42 对；22 对跨 split；无标签冲突 |
| dHash Hamming ≤ 10 | 48 对；25 对跨 split；1 对标签冲突 |

测试集中多张与 train/valid 近重复（如 `shedding-8`、`shedding-25`、`687967896`、`shedding-101` 等），旧测试准确率因此偏高。

### 2.3 标签、物种与域偏差

- `gecko-state-v2` 的 1120 张原始 gecko1 派生图里，**845 张 normal 中有 38 张原图带 `gecko-abnormal`（疾病 / 外伤）标注**，与产品边界（不做健康诊断）冲突，且是典型标签噪声（病伤外观被当成 normal）。
- CLIP 零样本物种筛查（12 类提示词，本地 `openai/clip-vit-base-patch32`；人工抽检）显示：v2 的 normal 中目标物种（豹纹 / 肥尾守宫）约 46 / 913，shedding 中约 61 / 295；其余大量为变色龙、鬣蜥、安乐蜥、鬃狮蜥、石龙子、其他壁虎等。**物种与标签强相关**：原始 gecko1 的 shedding 里豹纹 / 肥尾占比较高，而 normal 绝大多数是其他爬宠；模型容易学到「豹纹守宫 = shedding」而不是蜕皮特征。
- 用户测试：3 张上传图中 2 张判 shedding（置信度约 0.999），1 张白底图被质量门判 `overexposed` 未分类；用户反馈准确率不行。离线自评 v2（未开质量门）：train 0.9732、valid 0.9427、test 0.9375；47 个错误中 35 个 normal → shedding 误报、12 个 shedding → normal 漏报；高置信误判集中在非目标物种、病伤图、白底 / 浅色图与低分辨率图。v2 在测试集目标物种子集（11 张）上仅 0.7273。

## 3. P48-B 数据集 v4 设计

### 3.1 来源与标签口径

- 来源：
  1. `gecko-state-v2` 中 CLIP 判为目标物种的图片，剔除带 `gecko-abnormal` 标注的 1 张；保留原标签并记录 `label_source`（`gecko1_annotation` 或 `web_human_review_v2`）。
  2. `data/collected_crops` 中 CLIP 判为目标物种且未在既有 `review.csv` 保留的候选（212 张唯一 dHash），通过 6 张拼图人工复核：仅保留清晰的正常 / 蜕皮单主体样本；丢弃水印 / 字幕、模糊、多主体、疑似其他物种与状态不明图；保留 161 张（normal 101 / shedding 60），`label_source=agent_visual_review_v4`。
- 标签口径（写入数据集卡）：`shedding` = 可见正在翘起 / 脱落的白色或半透明旧皮 / 皮屑；`normal` = 未见蜕皮迹象、皮肤完整；**不含**疾病 / 外伤、非目标物种、蒙白与状态不明图。
- 人工复核资产保存为 `data/state-dataset-v4-curation.csv`（已加入 `.gitignore` 例外，入库）。

### 3.2 去重与防泄漏

- 对所有 curation 图片计算 SHA-256 与 8×8 dHash；同 SHA-256、同相对原始 base（去掉 Roboflow `.rf.<hash>`）、dHash Hamming ≤ 8 的图片合并为同一组。
- 任何组内标签冲突 → 整组丢弃并记录（本次 1 组：`v2-021 normal` vs `col-S2-08 shedding`）。
- 每组保留一个代表（优先 v2 原裁剪，其次分辨率与字节数较大者），丢弃 20 张重复 / 近重复图。
- 按组分层随机划分 train / valid / test（seed=20261218，每组只出现在一个 split），得到互不重叠的 247 张。

### 3.3 产出与可重建性

- 目标目录 `ml/datasets/gecko-state-v4/`（L3，已 gitignore）：
  - `train/valid/test/{normal,shedding}/*.jpg`：统一 JPEG；
  - `manifest.csv`：文件、split、label、group、origin、原始文件名、来源相对路径、label_source、物种筛查、宽高、sha256、dhash、备注；
  - `stats.json`：数量、来源、剔除统计、`dataset_hash`；
  - `labels.json`、`dataset_card.md`。
- 构建脚本 `ml/build_state_dataset_v4.py`，读取 `data/state-dataset-v4-curation.csv`，血缘全部使用相对路径；不修改历史数据集。

### 3.4 构建结果（2026-12-18）

| 划分 | normal | shedding | 合计 |
|---|---|---|---|
| train | 99 | 73 | 172 |
| valid | 21 | 15 | 36 |
| test | 21 | 15 | 36 |
| 合计 | 141 | 103 | 244 |

来源：`gecko-state-v2` 目标子集 93 张（normal 43 / shedding 50；已剔除带 abnormal 标注的 1 张、CLIP 误筛的 3 张非目标物种图，并经近重复去重），`collected_crops` 人工复核 151 张（normal 98 / shedding 53）。标签来源：`agent_visual_review_v4` 151、`gecko1_annotation` 62、`web_human_review_v2` 31。curation 264 条经 SHA-256 / base / dHash ≤ 8 合并为 244 组，丢弃 1 个标签冲突组，最终 244 张；`dataset_hash=4f17d425...`。

## 4. P48-C 模型重训与评估结果（2026-12-18）

- 训练配置：
  - `gecko-state-v4`：resnet18、224、15 epoch、baseline 增强、类别频率加权交叉熵（与 v2 同配置基线）；
  - `gecko-state-v4a`：resnet18、30 epoch、strong 增强（RandomResizedCrop 0.55–1.0、旋转 15°、更强色彩扰动、高斯模糊、随机擦除）、label smoothing 0.05、weight_decay 5e-4；
  - `gecko-state-v4b`：在 v4a 基础上冻结 resnet18 前层，仅微调 `layer4` 与 `fc`（小样本减少过拟合）。
- 评估结果（同一预处理，未经过质量门）：

| 模型 | v4 干净测试集准确率 | normal P / R | shedding P / R | v4 test 混淆（TN / FP / FN / TP） | v4 valid 准确率 |
|---|---|---|---|---|---|
| v2（旧部署） | 0.7222 | 0.923 / 0.571 | 0.609 / 0.933 | 12 / 9 / 1 / 14 | 0.8056 |
| v4 基线 | 0.7778 | 0.810 / 0.810 | 0.733 / 0.733 | 17 / 4 / 4 / 11 | 0.6944 |
| v4a（强增强） | 0.7778 | 0.741 / 0.952 | 0.889 / 0.533 | 20 / 1 / 7 / 8 | 0.7500 |
| **v4b（强增强 + 冻骨干）** | **0.8611** | **0.944 / 0.810** | **0.778 / 0.933** | **17 / 4 / 1 / 14** | **0.8611** |

- 旧口径对照（只作连续性参考，旧测试集含大量非目标物种与历史泄漏，不能与 v4 测试集直接比较）：v2 旧 test 112 张准确率 0.9375，`gecko-state-v4b` 为 0.7857；旧测试集目标物种子集 11 张上 v2 为 0.7273、v4b 为 0.8182。
- 用户 3 张上传图（分类器直接输出，不经过质量门）：
  - 训练样本图 `085406...`：v2 判 shedding 0.9969；v4b 判 shedding 0.9997；
  - 黄色蜕皮图 `085850...`：两张模型均判 shedding（≥0.989）；
  - 白底图 `085932...`：服务端质量门先判 `overexposed` 未分类；直接分类 v2 偏 normal 0.604、v4b 偏 normal 0.928；
  - 黄色守宫图 `090011...`：**v2 判 shedding 0.9988，v4b 改判 normal 0.9956**（与用户反馈的误判方向一致；真值仍需用户确认）。
- 结论与边界：
  - v4b 在目标物种干净测试集上比 v2 高 13.9 个百分点，normal 误报明显减少，是本轮最佳候选；
  - 样本量仍小（train 172 / valid 36 / test 36），测试集准确率置信区间较宽，且全部是网图；
  - **默认部署仍保持 `gecko-state-v2`**，不直接替换 `SHEDGUARD_STATE_MODEL`；临时检测页可切到 v4b 供用户用真实照片验证；
  - `gecko-state-v4` / `v4a` / `v4b` 模型与 `ml/runs/gecko-state-v4*/summary.json` 保存在本机 L3，不入库；训练脚本与数据集构建脚本入库。

## 5. 风险与限制

- 真实饲养箱连续数据仍为 0；v4 全部来自网络可见光图，仍存在域偏差，不能替代 P12 / P48-D 的真实机位验证。
- 新增采集候选的标签为代理基于拼图的人工视觉复核，非专业标注；存在误标可能，`label_source` 已逐条区分，后续可用用户真值标签复核。
- 质量门（sharpness / lightness / saturated）仍来自旧网图标定；白底图会被判 `overexposed`，属于质量门行为，不是分类器准确率问题，需在真实场景单独校准。
- 目标物种筛选依赖 CLIP 零样本，边界样本（特写、颜色异常）可能误筛；本次通过人工复核目标候选并剔除 3 张明显误筛图，保留 `label_source` 追溯。

## 6. 下一步

1. 用用户真实饲养箱照片确认 v4b 在真实场景的表现；如用户同意，再把默认模型切到 v4b 并同步 `server/.env` 与文档。
2. 收集带真值标签的饲养箱照片（正常 / 正在蜕皮 / 蒙白 / 看不清原因）作为真实机位测试集与微调集（P48-D）。
3. 把数据集卡、`docs/data-inventory.md`、`ml/README.md`、`docs/handoff.md` 与 `docs/plan.md` 同步到最终结果。

## 7. 实施与验收记录

| 阶段 | 日期 | 产物 / 实证 | 状态 |
|---|---|---|---|
| P48-A 审计 | 2026-12-18 | v2 审计：1208 张、精确重复 8 组（3 跨 split）、base 重复 27 组（9 跨 split）、dHash ≤8 42 对（22 跨 split）、38 张 normal 带 abnormal、目标物种仅约 107 张且物种与标签混杂；CLIP 物种筛查 + 拼图人工复核 | ✅ 完成（审计脚本在 `.work/dataset-audit/`，未入库） |
| P48-B 数据集 v4 | 2026-12-18 | `ml/build_state_dataset_v4.py` + `data/state-dataset-v4-curation.csv` → `ml/datasets/gecko-state-v4/`（244 张：train 99/73、valid 21/15、test 21/15；manifest / stats / dataset card / labels） | ✅ 已产出并本地核对 |
| P48-C 候选训练 | 2026-12-18 | `gecko-state-v4`、`v4a`、`v4b` 三个候选；v4b（强增强 + 冻骨干）v4 干净测试集 0.8611、shedding 召回 0.9333、normal 精确率 0.9444；v2 同测试集 0.7222 | ✅ 候选已产出；默认部署未切换 |
| P48-C 用户确认真实样本 | — | 等待用户用真实照片在临时页核对 v4b；确认后再决定是否切换默认模型 | ⬜ 待用户 |
| P48-D 真实机位数据 | — | 需用户提供带真值标签的饲养箱照片（正常 / 正在蜕皮 / 蒙白 / 看不清原因） | ⬜ 待用户 |

**提交与 CI（2026-12-18）**：文档 / 规格 `84d51b0`、数据集构建脚本与 curation 清单 `b7ac843`、训练选项 `b74d4be`，经合并 `946f389` 进入 `develop`；GitHub CI 运行 `50203281356` 的 Python 3.12、Python 3.13、App 三路全绿。临时检测页已切到候选模型 `gecko-state-v4b` 供用户实拍验证；未下单、未改生产默认模型配置。

## 8. v5 续整理（2026-12-18）

### 8.1 对 v4 的进一步审计

- **视频级跨 split 泄漏**：v4 中 Bilibili 同一视频多帧被拆到 train / test（如 `BV1GV411B7DA`、`BV16T4y157jm`、`BV1dW411o7zD`、`BV1aW411b7cd`），原 dHash ≤8 分组没有抓住同一视频不同帧。
- **v2 来源仍混入非目标物种**：人工复核 v4 的 valid/test 拼图时发现 CLIP 零样本把变色龙、野生壁虎、鬣蜥等误判为豹纹 / 肥尾守宫（例如 `v2-007` 为变色龙、`v2-012` 为壁虎、`v2-051` 带 Adobe 水印），说明仅靠 CLIP 筛选不可靠。
- **采集候选标签存在少量不清晰 / 带水印项**；剩余未复核采集池仍有可补充的目标物种图片。

### 8.2 v5 整理动作

1. 人工复核 v4 的 93 张 v2 来源子集：仅保留清晰目标物种及可信标签，剔除 45 张非目标 / 不清晰图片（`v2` 保留 50 张：normal 15 / shedding 35）。
2. 剔除 7 张不清晰或带水印的采集图；从剩余 319 张未复核采集候选经 CLIP 筛选 + 人工拼图复核，新增 86 张（normal 79 / shedding 7），`label_source=agent_visual_review_v5`。
3. 新增 **Bilibili 视频 ID 分组**（同视频全部帧归同组），与 SHA-256 / base / dHash ≤8 一起分组；丢弃 1 个混合标签视频组（`BV1dW411o7zD`，5 帧 normal/shedding 混合）。
4. 产物：`data/state-dataset-v5-curation.csv`（298 条）、`ml/build_state_dataset_v5.py` → `ml/datasets/gecko-state-v5/`：**260 张**（train 124 normal / 58 shedding、valid 26 / 13、test 26 / 13）；无 SHA 重复、无跨 split 视频泄漏、无标签冲突组；`dataset_hash` 与 stats 一致（`verification.json`）。
5. 候选训练（与 v4b 同配方：强增强 + 冻骨干 30 epoch）：`gecko-state-v5`；另有强增强非冻结对照 `gecko-state-v5a`。

### 8.3 评估与结论（2026-12-18）

| 模型 | v5 干净测试集（39 张）准确率 | normal 召回 / shedding 召回 | 备注 |
|---|---|---|---|
| v4b（现有最佳候选） | **0.8462** | 0.808 / 0.923 | 未用 v5 训练，但在 v5 测试集上仍最好 |
| v5（强增强 + 冻骨干） | 0.7692 | 0.808 / 0.692 | v5 valid 0.7949 |
| v5a（强增强非冻结） | 0.6667 | 0.846 / 0.308 | valid 0.8205，测试更差 |
| v2（旧默认） | 0.641 | 0.538 / 0.846 | 旧模型 |

- 结论：v5 数据集在**物种纯度、视频级防泄漏与扩展样本量**上优于 v4，但新加入的 86 张人工复核标签仍可能含噪声，且正常样本偏多（124:58），当前 v5 / v5a 候选在 v5 测试集上**未超过 v4b**；因此 **默认模型仍为 v2、临时检测页仍用 v4b、v5 作为下一轮继续复核与训练的数据基线**，不把 v5 标为已完成验收。
- 下一步：继续人工复核 v5 新加入的 86 张（尤其 normal 标签）与 v5 测试集 13 张 shedding，补充更多人工确认的 shedding 样本；待用户提供真实饲养箱照片后再做 P48-D 与默认切换评审。

## 9. v6 续整理（2026-12-18）

### 9.1 复核发现

人工复核 v5 的 test / valid 拼图，发现 9 张需要剔除：`col-S2-27`（变色龙类非目标）、`col-S3-24`（非目标壁虎）、`col-S2-33`、`col-S4-07`、`col-S4-22`、`col-S4-34`、`col-S5-29`、`v5-N103`、`v5-N126`（标签不清晰 / 疑似误标）。其余分组与防泄漏规则继承 v5。

### 9.2 v6 结果（2026-12-18）

- 产物：`data/state-dataset-v6-curation.csv`（289 条）+ `ml/build_state_dataset_v6.py` → `ml/datasets/gecko-state-v6/`：**251 张**（train 119 normal / 56 shedding、valid 26 / 12、test 26 / 12）；校验通过：无 SHA 重复、无跨 split 视频泄漏、无标签冲突组。
- 候选训练：`gecko-state-v6`（强增强 + 冻骨干 30 epoch）在 v6 测试集 **0.8158**（normal P/R 0.880/0.846，shedding P/R 0.692/0.750）。
- 同一 v6 清洗测试集（38 张）对比：v5 0.9474、v4b 0.9211、v6 0.8158、v2 0.6316。样本量小（1 张约 2.6%），v5 与 v4b 差距 1 张图，不据此切换模型。
- 结论：**最新数据集统一用 v6**；默认部署仍为 v2，临时检测页仍为 v4b；v5 / v6 候选模型保留在 L3 供对比。下一阶段重点：继续人工复核剩余标签，并等待用户真实饲养箱带真值标签照片做 P48-D。

## 10. v7 续整理（2026-12-18）

### 10.1 复核发现

继续复核 v6 的 `agent_visual_review_v5` 新样本，发现：

- 非目标 / 不清晰：`v5-N113` 为冠纹守宫类（crested gecko 类），`v5-N024` 白色守宫状态不明确，`v5-N119` 疑似其他壁虎，均剔除；
- 标签误标为 normal 但实际可见翘皮 / 脱皮：`v5-N013`、`v5-N004`、`v5-N134`、`v5-N115` 纠正为 `shedding`；`v5-N133` 同样应纠正，但与近重复组 `v5-N049`（normal）标签冲突，整组丢弃；
- 其余分组与防泄漏规则继承 v6（SHA-256 / base / Bilibili 视频 ID / dHash ≤ 8）。

### 10.2 v7 结果（2026-12-18）

- 产物：`data/state-dataset-v7-curation.csv`（286 条）+ `ml/build_state_dataset_v7.py` → `ml/datasets/gecko-state-v7/`：**247 张**（train 115 normal / 58 shedding、valid 24 / 13、test 24 / 13）；`verification.json` 校验通过（无 SHA 重复、无跨 split 视频泄漏、无标签冲突）。
- 候选训练 `gecko-state-v7`（强增强 + 冻骨干 30 epoch）：valid 0.8649，v7 测试集 **0.8919**（normal P/R 0.880/0.917，shedding P/R 0.846/0.846）。
- 同一 v7 清洗测试集（37 张）对比：v5 / v6 0.9730、v4b 0.9189、v7 0.8919、v2 0.6757；1 张差异约 2.7%，不据此切换模型。
- 结论：**最新数据集统一用 v7**；默认部署仍为 v2，临时检测页仍用 v4b；继续逐张复核新标签，最终需要用户真实饲养箱带真值标签照片做外部验证（P48-D）。

## 11. v8 固定划分、跨版本泄漏审计与多智能体复核（2026-12-18）

> **重要修正**：§8–§10 中的跨版本模型对比（如 v5/v6 在 v7 test 0.9730、v4b 0.9189）因每次重建重新随机划分 split，后一版 test 的部分图片出现在前一版模型训练集中，属于**泄漏污染后的虚高值，已作废**。模型比较只使用本节固定 split 的干净结果。

### 11.1 跨版本泄漏与评估协议修正

- 多智能体模型实验发现：`v4b` / `v5` / `v6` 的训练集与 v7 valid+test 分别有 **33 / 49 / 32 张** SHA-256 重叠（v5 与 v7 valid 24/37、test 25/37），故它们在 v7 及之后版本的测试分数不可用于模型比较；`gecko-state-v7` 模型只训练 v7 train，与 v7/v8 valid/test 无重叠。
- v8 构建规则改为**固定 split**：valid 完全沿用 v7（37 张不变）；test 以 v7 test 为基础，只做已确认的标签修正、剔除 1 张不清晰图与 3 张未见新图补充；其余新候选只进 train。之后版本继续沿用该固定 valid/test，除非另立协议。
- 验证：`ml/datasets/gecko-state-v8/verification.json` 确认 valid 与 v7 完全一致；test = v7 test 去掉 `col-S4-11`、`v5-N001`（及同组近重复）normal→shedding、新增 `v8-T051` / `v8-T038` / `v8-T018`；无 SHA 重复、无跨 split 视频泄漏、无标签冲突组；`dataset_hash = d02d1d28586df6063a8c745d7751a032d0e52c91e2a964b200b8cd3425bba8e8`。

### 11.2 v8 数据集（最新整理版）

- 产物：`data/state-dataset-v8-curation.csv`（297 条）+ `ml/build_state_dataset_v8.py` → `ml/datasets/gecko-state-v8/`：**258 张**（train 121 normal / 61 shedding、valid 24 / 13、test 24 / 15）。
- 数据改动：
  1. test 标签修正：`v5-N001`、`col-S1-04`、`v5-N002` 同近重复组 normal→shedding（代表 `v5-N001` 在 test）；剔除 `col-S4-11`（无明显蜕皮证据）；
  2. 从未用采集池 Top80 人工复核新增 12 张：5 张 shedding（`v8-T031`、`T038`、`T051`、`T052`、`T073`）+ 7 张 normal（`v8-T018`、`T019`、`T036`、`T037`、`T061`、`T062`、`T080`）；其中 `T051`、`T038`、`T018` 作为新 test 候选（v7/v8 均未训练过），其余进 train；
  3. 分组仍按 SHA-256 / 原始 base / Bilibili 视频 ID / dHash ≤ 8 合并，丢弃 2 个历史标签冲突组。

### 11.3 干净模型评估（仅用 v8 固定 valid/test，每张图均未参与对应模型训练）

| 模型（训练集） | v8 valid（37 张） | v8 test（39 张） | test normal P/R | test shedding P/R |
|---|---:|---:|---|---|
| **v7 模型（v7 train）** | 0.8108 | **0.9231（36/39）** | 0.957 / 0.917 | 0.875 / 0.933 |
| exp03（v7 train，seed 123，cv2+TTA） | 0.8919 | 0.8974 | 0.885 / 0.958 | 0.923 / 0.800 |
| v8-s123（v8 train） | 0.8649 | 0.8718 | 0.913 / 0.875 | 0.812 / 0.867 |
| v8-s42（v8 train） | 0.8108 | 0.8462 | 0.821 / 0.958 | 0.909 / 0.667 |
| v8-s7（v8 train） | 0.8108 | 0.7436（TTA 0.8205） | — | — |

- 模型实验子代理在 v7 上完成 8 组配方（基线多种子、balanced sampler、部分/全量冻结、损失权重开关；严格只用 valid 选型，test 仅锁定 top2 后报告一次）：
  - valid 最优 `exp03-base-s123`（强增强 + 冻 layer4/fc，lr 1e-3，seed 123，cv2+TTA）valid 0.8919、v7 test 0.8378（阈值 0.5）；第二 `exp06-partial-lr5e4-s42` valid 0.8649、test 0.7838。
  - 未找到稳定超过 v7 模型（v7 test 0.8919）的新配方；valid 扫描出的高阈值（如 0.65）在 test 上降低 shedding 召回，**建议保持部署阈值 0.5**；valid 仅 37 张，选型方差大。
  - 新增数据后的 v8 三个种子模型也未超过 v7 模型（v8 test 最佳 0.8718 < v7 0.9231）；结论：**最新数据集用 v8；干净评估最佳候选仍为 `gecko-state-v7.onnx`；不切换默认部署（仍 v2）**；临时检测页建议从 v4b 切换到 v7 候选（若已切换，以实际进程环境为准）。
- 数据审计子代理发现：
  - collected_crops 779 条中 v7 已处理 228 条，未用池 551 条，dHash 近重复剔除 25 条后 526 条候选；Top80 人工复核后取 12 条入 v8；Top80 中另 17 条旧 review shedding 已在 v2 train（含 Bilibili 视频帧），不重复纳入；
  - gecko1 未用 269 条 shedding P1 候选里 243 条已在 v2、36 条仅皮屑框（无 `gecko` 框）低优先；39 条 `gecko-abnormal` 不并入二分类；
  - 6 张临时检测页上传图：DB 无真值、无 `state_corrections`，其中含旧训练图/网图/知乎水印图，不能用于计算准确率或代替真实机位验收；`contribution_samples=0`；本机 `server/.env` 的贡献上传管线开关与用户每用户默认开关未改动。

### 11.4 下一步

1. 临时检测页切到 v7 候选模型供用户继续实拍；生产默认保持 v2，直到用户确认真实饲养箱效果。
2. 继续补充真实饲养箱带真值标签照片（normal / shedding / 蒙白 / 看不清）；用固定 split 校准阈值与最终切换评审（P48-D）。
3. 剩余候选池按需继续人工复核（优先第二批未用 shedding 来源），但不再以网图无休止重划分；任何新版本必须沿用固定 valid/test 或另立清晰评估协议。

