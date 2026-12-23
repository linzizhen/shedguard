# 数据资产总账

> 目的：让任何人（包括未来的 AI 代理）一眼看清「项目里有哪些数据、从哪来、多大、能不能再生、喂给哪个模型、现在还有效吗」。
> 维护约定：新增数据必须先在本文件登记，再改脚本；作废版本在 §5 加墓碑行，不删历史记录。
> 生成日期 2026-11-27；2026-12-18 P48 更新（新增 v4 候选数据集与 curation 人工清单，v2/v3 记录保留）。数据规模以当日磁盘为准。

## 0. 一句话

**真正不可再生的只有两样**：`data/raw/gecko1/`（源图 + 原始分割标注）与 `data/collected_crops/review.csv`（325 条人工判定）。其余全部是可重建的加工产物或抓取原图。

## 1. 三层结构

| 层 | 含义 | 处理原则 | 对应目录 |
|---|---|---|---|
| **L1 原始 / 人工** | 外部获取或人工判定，丢了无法复原 | 只读；改动前先备份 | `data/raw/gecko1/`、`data/collected/*`、`data/collected_crops/review.csv` |
| **L2 中间** | 由 L1 经脚本加工，可重算 | 可删，脚本重建 | `data/collected_crops/*`（除 `review.csv`） |
| **L3 派生** | 训练 / 评估用的数据集与模型 | 全部 gitignore，脚本重建 | `ml/datasets/*`、`ml/runs/*`、`ml/models/*` |

## 2. 逐项清单

| 路径 | 内容 | 规模 | 层 | 可再生 | 状态 |
|---|---|---|---|---|---|
| `data/raw/gecko1/` | Roboflow `gecko_1` v1 导出，YOLO-seg 3 类（`gecko` / `gecko-abnormal` / `gecko-shedding`） | 1163 图 + 1163 标签（train 684、valid 363、test 116）+ `data.yaml` + `README.roboflow.txt` | L1 | ❌ 否 | 现行基线 |
| `data/collected/` | 按来源抓取的原图：`bilibili` 126、`sogou` 196、`bing_*` 共 436、`inat` 21 | 780 图 ≈ 100 MB | L1 | ❌ 否 | 现行 |
| `data/collected_crops/` | 检测器裁剪 + 自动打标产物：11 个来源子目录、`manifest.csv`（779 行）、`dedup.csv`（723 簇） | 779 裁剪图 ≈ 94 MB | L2 | ✅ 是（`curate_collected.py` + `dedup_collected.py`） | 现行 |
| `data/collected_crops/review.csv` | 人工逐张判定：`cluster_id,source,repr_name,repr_crop,member_count,auto_votes,label,reason` | 325 条（含表头 326 行） | **L1 人工** | ❌ 否 | **硬资产** |
| `ml/datasets/gecko-det/` | 检测集，单类 `gecko`，分割多边形转外接框 | 1120 图 / 1124 框（train 659、valid 349、test 112）；`dataset.yaml` + `stats.json` | L3 | ✅ 是（`prepare_detection_dataset.py`） | 现行，检测器训练集 |
| `ml/datasets/README.md` | 数据集总索引：各状态数据集版本用途、来源人工资产、模型对应关系与重建命令 | — | 文档 | ❌ 手工维护（已入库） | 2026-12-18 起持续更新，最新到 v8 |
| `ml/datasets/gecko-state/` | 状态分类集 **v1**，`normal` 845 / `shedding` 275 | 1120 图（train 507/152、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset.py`） | **已作废**，见 §5 |
| `ml/datasets/gecko-state-v2/` | 状态分类集 **v2** = v1 + 88 张人工复核网络图 | 1208 图（train 575/172、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset_v2.py`） | **当前默认部署模型训练集**；已知存在跨划分近重复、病伤图、非目标物种与物种-标签混杂，P48 起不再作为清洗目标 |
| `ml/datasets/gecko-state-v3/` | 状态分类集 **v3** = v2 + 298 张置信度硬门控网络图 | 1506 图（train 627/418、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset_v3.py`） | **实验版，未部署** |
| `ml/datasets/gecko-state-v4/` | 状态分类集 **v4（P48 清理版）** = v2 目标物种子集 93 + 采集人工复核 151；只保留豹纹 / 肥尾守宫、去重分组隔离、剔除 abnormal 与非目标物种 | 244 图（train 99/73、valid 21/15、test 21/15）；`labels.json` + `stats.json` + `manifest.csv` + `dataset_card.md` + `README.md` + `verification.json` | L3 | ✅ 是（`ml/build_state_dataset_v4.py` 读取 `data/state-dataset-v4-curation.csv`） | 上一版候选；完整性校验通过；v4b 候选模型（v4 干净测试集 0.8611）；保留作对比，视频级分组不完善 |
| `ml/datasets/gecko-state-v5/` | 状态分类集 **v5（P48 续整理版）** = v4 剔除 45 张非目标 / 不清晰 v2 图、7 张不清晰采集图 + 新增 86 张人工复核采集候选；增加 Bilibili 视频 ID 分组 | 260 图（train 124/58、valid 26/13、test 26/13）；`labels.json` + `stats.json` + `manifest.csv` + `dataset_card.md` + `README.md` + `verification.json` | L3 | ✅ 是（`ml/build_state_dataset_v5.py` 读取 `data/state-dataset-v5-curation.csv`） | 上一版续整理；校验通过；v5 模型在 v6 清洗测试集上 0.9474，保留作对比 |
| `ml/datasets/gecko-state-v6/` | 状态分类集 **v6（P48 续整理 2）** = v5 剔除 9 张确认非目标 / 标签不清晰测试与验证图；继承视频 ID / base / dHash 分组 | 251 图（train 119/56、valid 26/12、test 26/12）；`labels.json` + `stats.json` + `manifest.csv` + `dataset_card.md` + `README.md` + `verification.json` | L3 | ✅ 是（`ml/build_state_dataset_v6.py` 读取 `data/state-dataset-v6-curation.csv`） | 上一版；校验通过；v6 测试集 0.973（v5 同），保留作对比 |
| `ml/datasets/gecko-state-v7/` | 状态分类集 **v7（P48 续整理 3）** = v6 继续复核 agent_v5 新样本：剔除 3 张非目标 / 不清晰图，纠正 4 张 normal→shedding（另 1 组因冲突丢弃）；继承分组规则 | 247 图（train 115/58、valid 24/13、test 24/13）；`labels.json` + `stats.json` + `manifest.csv` + `dataset_card.md` + `README.md` + `verification.json` | L3 | ✅ 是（`ml/build_state_dataset_v7.py` 读取 `data/state-dataset-v7-curation.csv`） | 上一版；**固定划分基线**：v8 沿用其 valid/test（另修正 test 标签与 3 张新增 test）；v7 模型在 v8 固定 test 上 0.9231（干净对比最佳） |
| `ml/datasets/gecko-state-v8/` | 状态分类集 **v8（P48 续整理 4，固定划分）** = v7 人工清单 + 修正 test 标签（`v5-N001` 及近重复组共 3 条 normal→shedding）+ 剔除 1 张不清晰图 + 新增 12 张未用采集候选（5 shedding / 7 normal；3 张进 test、9 张进 train）；valid/test 沿用 v7 固定划分 | 258 图（train 121/61、valid 24/13、test 24/15）；`labels.json` + `stats.json` + `manifest.csv` + `dataset_card.md` + `README.md` + `verification.json` | L3 | ✅ 是（`ml/build_state_dataset_v8.py` 读取 `data/state-dataset-v8-curation.csv`） | **最新数据集**；校验通过（valid 与 v7 完全一致；无 SHA 重复、无跨 split 视频泄漏、无标签冲突）；v8 固定 test：v7 模型 0.9231、exp03 0.8974、v8 候选 0.8718（最佳 seed 123）；默认模型仍 v2 |
| `data/state-dataset-v4-curation.csv` | P48 v4 人工整理清单：v2 目标子集 + 采集目标候选人工复核的来源、标签与物种筛查 | 264 条候选记录（经近重复合并与 1 个标签冲突组丢弃后产出 v4 244 张） | **L1 人工** | ❌ 否 | 已入库（`.gitignore` 例外）；v4 构建输入 |
| `data/state-dataset-v5-curation.csv` | P48 v5 人工整理清单：v4 清单剔除误筛 / 不清晰项 + 新增 86 条采集人工复核 | 298 条候选记录（产出 v5 260 张） | **L1 人工** | ❌ 否 | 已入库（`.gitignore` 例外）；v5 构建输入 |
| `data/state-dataset-v6-curation.csv` | P48 v6 人工整理清单：v5 清单剔除 9 张非目标 / 标签不清晰图 | 289 条候选记录（产出 v6 251 张） | **L1 人工** | ❌ 否 | 已入库（`.gitignore` 例外）；v6 构建输入 |
| `data/state-dataset-v7-curation.csv` | P48 v7 人工整理清单：v6 清单剔除 3 张非目标 / 不清晰图并纠正 5 条（其中 1 组冲突丢弃） | 286 条候选记录（产出 v7 247 张） | **L1 人工** | ❌ 否 | 已入库（`.gitignore` 例外）；v7 构建输入 |
| `data/state-dataset-v8-curation.csv` | P48 v8 人工整理清单：v7 清单 + v8 复核标签修正（`v5-N001` 及近重复组）+ 12 张未用 Top80 候选 | 297 条候选记录（产出 v8 258 张） | **L1 人工** | ❌ 否 | 已入库（`.gitignore` 例外）；v8 构建输入 |
| `ml/models/gecko-det.onnx` | 检测器导出（12.2 MB） | — | L3 | ✅ 是（`train_detector.py`） | 现行 |
| `ml/models/gecko-state-v2.onnx` + `.labels.json` | 状态分类器 v2 导出（42.7 MB） | — | L3 | ✅ 是（`train_state_classifier.py --name gecko-state-v2`） | **当前默认部署模型**（未切换） |
| `ml/models/gecko-state-v3.onnx` + `.labels.json` | 状态分类器 v3 导出（42.7 MB） | — | L3 | ✅ 是 | 实验，未部署 |
| `ml/models/gecko-state-v4b.onnx` + `.labels.json` | P48 候选状态分类器（resnet18，强增强 + 冻结前层），42.7 MB | — | L3 | ✅ 是（`train_state_classifier.py --name gecko-state-v4b --dataset ml/datasets/gecko-state-v4 --augment strong --freeze-backbone ...`） | 历史候选（v4 训练集）；**跨版本对比分数不作数**（训练集与 v7/v8 test 有重叠）；临时检测页曾使用；未替换默认 |
| `ml/models/gecko-state-v5.onnx` / `v5a.onnx` + `.labels.json` | P48 v5 候选（v5：强增强 + 冻骨干；v5a：强增强非冻结），各 42.7 MB | — | L3 | ✅ 是（`--dataset ml/datasets/gecko-state-v5`） | 历史实验候选；跨版本对比分数被旧划分泄漏污染，勿引用 |
| `ml/models/gecko-state-v6.onnx` + `.labels.json` | P48 v6 候选（强增强 + 冻骨干），42.7 MB | — | L3 | ✅ 是（`--dataset ml/datasets/gecko-state-v6`） | 历史实验候选；跨版本对比分数被旧划分泄漏污染，勿引用 |
| `ml/models/gecko-state-v7.onnx` + `.labels.json` | P48 v7 候选（强增强 + 冻骨干），42.7 MB | — | L3 | ✅ 是（`--dataset ml/datasets/gecko-state-v7`） | **当前干净评估最佳候选**：v8 固定 test 0.9231（normal P/R 0.957/0.917，shedding P/R 0.875/0.933），valid 0.8108；未替换默认；建议临时检测页切到该模型 |
| `ml/runs/` | 训练权重与评估记录：`gecko-det/summary.json`、`gecko-state-v2/{summary.json,weights/best.pt}`、`gecko-state-v4*/summary.json`、`robustness/`、`quality-gate/`、`zeroshot/`、`threshold-swap-v2v3.json` | ≈ 180 MB（新增 v4 三个候选权重） | L3 | ✅ 是 | 评估档案，权重可删（onnx 已导出） |

## 3. 血缘（谁生成谁）

```text
data/raw/gecko1 ──prepare_detection_dataset.py──▶ ml/datasets/gecko-det ──train_detector.py──▶ ml/models/gecko-det.onnx
data/raw/gecko1 ──build_state_dataset.py──────▶ ml/datasets/gecko-state (v1)
data/collected/* ──curate_collected.py────────▶ data/collected_crops/{裁剪图, manifest.csv}
                ──dedup_collected.py─────────▶ dedup.csv ──review_collected.py──▶ review.csv（人工）
gecko-state + review.csv ──build_state_dataset_v2.py──▶ gecko-state-v2 ──train_state_classifier.py──▶ gecko-state-v2.onnx
gecko-state-v2 + manifest ──build_state_dataset_v3.py─▶ gecko-state-v3 ──train_state_classifier.py──▶ gecko-state-v3.onnx
```

## 4. 重建顺序（从零到可训练）

```powershell
# 在仓库根目录；解释器 .\.venv\Scripts\python.exe
.\.venv\Scripts\python.exe ml\prepare_detection_dataset.py          # → gecko-det
.\.venv\Scripts\python.exe ml\build_state_dataset.py                # → gecko-state (v1)
$env:PYTHONPATH="server\src"
.\.venv\Scripts\python.exe ml\curate_collected.py                   # → collected_crops 裁剪 + manifest
.\.venv\Scripts\python.exe ml\dedup_collected.py                    # → dedup.csv + 拼图
.\.venv\Scripts\python.exe ml\review_collected.py                   # → review.csv（需人工逐张判定）
.\.venv\Scripts\python.exe ml\build_state_dataset_v2.py             # → gecko-state-v2
.\.venv\Scripts\python.exe ml\build_state_dataset_v3.py             # → gecko-state-v3（可选，实验）
.\.venv\Scripts\python.exe ml\build_state_dataset_v4.py             # → gecko-state-v4（P48，读取 curation 清单）
.\.venv\Scripts\python.exe ml\build_state_dataset_v5.py             # → gecko-state-v5（P48 续整理，含视频 ID 分组）
.\.venv\Scripts\python.exe ml\build_state_dataset_v6.py             # → gecko-state-v6（P48 续整理 2，剔除 9 张不清晰 / 非目标图）
.\.venv\Scripts\python.exe ml\build_state_dataset_v7.py             # → gecko-state-v7（P48 续整理 3，继续纠正 agent_v5 标签）
.\.venv\Scripts\python.exe ml\build_state_dataset_v8.py             # → gecko-state-v8（P48 续整理 4，固定沿用 v7 valid/test + 新 test 提示）
```

P48-C 候选模型训练（与 v2 同配置基线 / 强增强冻骨干）：

```powershell
$env:TORCH_HOME=".tmp\torch"; $env:MPLCONFIGDIR=".tmp\mpl"; $env:TEMP=".tmp"; $env:TMP=".tmp"
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v4 --dataset ml\datasets\gecko-state-v4 --arch resnet18 --epochs 15
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v4b --dataset ml\datasets\gecko-state-v4 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005 --freeze-backbone
```

> 本机 ONNX 导出会写 `ml/models/` 并清理临时外部权重目录；在 DSH 沙箱下若报 `PermissionError: [WinError 5]`，该导出步骤需要以完整权限执行（训练本身不需要）。

## 5. 版本与墓碑

| 版本 | 状态 | 依据 |
|---|---|---|
| `gecko-state`（v1） | **作废** | 1120 张图 100% 被 v2 覆盖（1112/1112 唯一字节相同）；保留仅为 v2 的构建基线，不要直接训练 |
| `gecko-state-v2` | **当前默认部署模型训练集** | 测试准确率 0.9286 / 蜕皮召回 0.8125（`ml/README.md` §v2）；P48 审计发现跨划分近重复、38 张 abnormal 病伤图与大量非目标物种，物种与标签混杂；在 v4 干净测试集上准确率仅 0.7222 |
| `gecko-state-v3` | **实验，未部署** | 弱模型打标导致精确率 0.7838（正常日约每 10 天误报 1 次） |
| `gecko-state-v4` | **候选数据集（P48）** | 目标物种 244 张（train 99/73、valid 21/15、test 21/15）；`gecko-state-v4b` 在 v4 干净测试集 0.8611（normal P/R 0.944/0.810，shedding P/R 0.778/0.933）；存在视频级跨 split 泄漏，v5 已修复 |
| `gecko-state-v5` | **历史候选数据集（P48 续整理）** | 260 张（train 124/58、valid 26/13、test 26/13）；人工剔除 v2 非目标 / 不清晰 45 张、采集不清晰 7 张，新增 86 张人工复核；视频 ID 分组无跨 split 泄漏；跨版本对比分数因旧划分泄漏不作数 |
| `gecko-state-v6` | **历史候选（P48 续整理 2）** | 251 张（train 119/56、valid 26/12、test 26/12）；在 v5 基础剔除 9 张确认非目标 / 标签不清晰 test/valid 图；校验通过；跨版本对比分数因旧划分泄漏不作数 |
| `gecko-state-v7` | **固定划分基线（P48 续整理 3）** | 247 张（train 115/58、valid 24/13、test 24/13）；继续复核 agent_v5 新样本；v8 沿用其 valid/test（修正 1 条标签 + 剔除 1 张 + 3 张新增 test）。干净评估：v7 模型在 v8 固定 test 0.9231、valid 0.8108 |
| `gecko-state-v8` | **最新数据集（P48 续整理 4）** | 258 张（train 121/61、valid 24/13、test 24/15）；固定划分；新增 12 张未用采集候选（5 shedding / 7 normal）；校验通过；v8 固定 test：v7 模型 0.9231、exp03 0.8974、v8 候选 0.8718（seeds 42/7/123 中最佳）；默认模型仍 v2 |
| 外部「蜕皮 - v2」Roboflow 包 | **不采纳** | 审计为 `gecko1` 的重复导出：1135 源图 100% 重合，极限新增 9 张，且含 3105 个重复文件、1803 个空标签、`gecko-abnormal` 为疾病/外伤标注 |

## 6. 保护清单（删前必须确认）

- `data/raw/gecko1/`：1163 图 + 1163 标签（原始标注，无法复原）
- `data/collected/*`：780 张抓取原图（来源分散，重抓结果不可重现）
- `data/collected_crops/review.csv`：325 条人工判定（唯一的人工标注资产，且已入库 Git）
- `data/state-dataset-v4-curation.csv`：P48 人工整理清单（264 条候选记录，已入库；v4 重建依赖）
- `data/state-dataset-v5-curation.csv`：P48 v5 人工整理清单（298 条候选记录，已入库；v5 重建依赖）
- `data/state-dataset-v6-curation.csv`：P48 v6 人工整理清单（289 条候选记录，已入库；v6 重建依赖）
- `data/state-dataset-v7-curation.csv`：P48 v7 人工整理清单（286 条候选记录，已入库；v7 重建依赖）
- `data/state-dataset-v8-curation.csv`：P48 v8 人工整理清单（297 条候选记录，已入库；v8 重建依赖）

## 7. 已知问题

1. **v2/v3 重复副本占 47.8%**：v2 ⊃ v1、v3 ⊃ v2 各存一份完整拷贝；v4 改为新版本独立目录，仅 244 张目标物种，不复制历史全集。
2. **v4 已修复血缘绝对路径**：v4 的 `manifest.csv` / `stats.json` 全部使用相对路径；旧的 `dataset.yaml` / `stats.json` 仍有历史绝对路径记录（换机后需重跑生成脚本）。
3. **零红外 / 零真实机位**：全部是可见光网络图，真实饲养箱数据为 0（P12 / P48-D 阻塞于真实数据）。
4. **`gecko-abnormal` 是疾病/外伤**，不是「卡皮」，与产品硬边界「不做健康诊断」冲突；v4 已剔除（含 `gecko-abnormal` 标注及明显病伤图），不得并入。
5. **蒙白类样本为零**：`gecko-shedding` 全是「皮正在掉」瞬间，没有静止蒙白态（P13 待 ≥150 张）。
6. **v2 物种-标签混杂**：目标物种在 v2 中仅约 107 张且 normal/shedding 分布不均；v4 已限定目标物种并人工复核采集候选，但标签多为代理视觉复核（`label_source` 已区分），仍需要用户真实样本确认。
7. **跨版本对比泄漏（2026-12-18 发现）**：v4/v5/v6/v7 每次重建都按 seed 重划 split，导致后一版的 valid/test 图片出现在前一版模型的训练集中（v4b/v5/v6 与 v7 valid+test 分别重叠 33/49/32 张），旧对比分数（如 v5/v6 在 v7 test 0.9730）是泄漏污染后的虚高值，不能作模型优劣依据；**v8 起固定沿用 v7 的 valid/test**，模型比较只使用同一固定 split 下的干净结果（见规格 §11）。

## 8. 维护规则

- 命名：检测集 `gecko-det`；状态集 `gecko-state(-vN)`。新版本**递增、不覆盖**旧版，每版必须带 `stats.json` + `labels.json`。
- 新增数据源先登记本表，再写构建脚本；脚本必须写相对路径血缘。
- 删除任何 L1 资产前，先按 §6 逐项确认。
