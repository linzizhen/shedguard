# 数据资产总账

> 目的：让任何人（包括未来的 AI 代理）一眼看清「项目里有哪些数据、从哪来、多大、能不能再生、喂给哪个模型、现在还有效吗」。
> 维护约定：新增数据必须先在本文件登记，再改脚本；作废版本在 §5 加墓碑行，不删历史记录。
> 生成日期 2026-11-27；数据规模以当日磁盘为准。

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
| `ml/datasets/gecko-state/` | 状态分类集 **v1**，`normal` 845 / `shedding` 275 | 1120 图（train 507/152、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset.py`） | **已作废**，见 §5 |
| `ml/datasets/gecko-state-v2/` | 状态分类集 **v2** = v1 + 88 张人工复核网络图 | 1208 图（train 575/172、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset_v2.py`） | **当前部署版** |
| `ml/datasets/gecko-state-v3/` | 状态分类集 **v3** = v2 + 298 张置信度硬门控网络图 | 1506 图（train 627/418、valid 258/91、test 80/32）；`labels.json` + `stats.json` | L3 | ✅ 是（`build_state_dataset_v3.py`） | **实验版，未部署** |
| `ml/models/gecko-det.onnx` | 检测器导出（12.2 MB） | — | L3 | ✅ 是（`train_detector.py`） | 现行 |
| `ml/models/gecko-state-v2.onnx` + `.labels.json` | 状态分类器 v2 导出（42.7 MB） | — | L3 | ✅ 是（`train_state_classifier.py --name gecko-state-v2`） | **当前部署模型** |
| `ml/models/gecko-state-v3.onnx` + `.labels.json` | 状态分类器 v3 导出（42.7 MB） | — | L3 | ✅ 是 | 实验，未部署 |
| `ml/runs/` | 训练权重与评估记录：`gecko-det/summary.json`、`gecko-state-v2/{summary.json,weights/best.pt}`、`robustness/`、`quality-gate/`、`zeroshot/`、`threshold-swap-v2v3.json` | ≈ 45 MB | L3 | ✅ 是 | 评估档案，`best.pt` 42.7 MB 可删（onnx 已导出） |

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
```

## 5. 版本与墓碑

| 版本 | 状态 | 依据 |
|---|---|---|
| `gecko-state`（v1） | **作废** | 1120 张图 100% 被 v2 覆盖（1112/1112 唯一字节相同）；保留仅为 v2 的构建基线，不要直接训练 |
| `gecko-state-v2` | **部署版** | 测试准确率 0.9286 / 蜕皮召回 0.8125（`ml/README.md` §v2） |
| `gecko-state-v3` | **实验，未部署** | 弱模型打标导致精确率 0.7838（正常日约每 10 天误报 1 次） |
| 外部「蜕皮 - v2」Roboflow 包 | **不采纳** | 审计为 `gecko1` 的重复导出：1135 源图 100% 重合，极限新增 9 张，且含 3105 个重复文件、1803 个空标签、`gecko-abnormal` 为疾病/外伤标注 |

## 6. 保护清单（删前必须确认）

- `data/raw/gecko1/`：1163 图 + 1163 标签（原始标注，无法复原）
- `data/collected/*`：780 张抓取原图（来源分散，重抓结果不可重现）
- `data/collected_crops/review.csv`：325 条人工判定（唯一的人工标注资产，且已入库 Git）

## 7. 已知问题

1. **重复副本占 47.8%**：`ml/datasets` 下 4954 个图像文件只有 2587 份唯一字节，2367 个重复文件、84.5 MB；原因是 v2 ⊃ v1、v3 ⊃ v2 各存一份完整拷贝。
2. **血缘写死机器绝对路径**：`dataset.yaml` / `stats.json` 里有 `D:/shedguard/...`，违反 AGENTS.md「不得使用机器绝对路径」；换机或换盘符后 `dataset.yaml` 的 `path:` 会失效。
3. **零红外 / 零真实机位**：全部是可见光网络图，真实饲养箱数据为 0（P12 阻塞于硬件）。
4. **`gecko-abnormal` 是疾病/外伤**，不是「卡皮」，与产品硬边界「不做健康诊断」冲突；已排除，不得并入。
5. **蒙白类样本为零**：`gecko-shedding` 全是「皮正在掉」瞬间，没有静止蒙白态（P13 待 ≥150 张）。

## 8. 维护规则

- 命名：检测集 `gecko-det`；状态集 `gecko-state(-vN)`。新版本**递增、不覆盖**旧版，每版必须带 `stats.json` + `labels.json`。
- 新增数据源先登记本表，再写构建脚本；脚本必须写相对路径血缘。
- 删除任何 L1 资产前，先按 §6 逐项确认。
