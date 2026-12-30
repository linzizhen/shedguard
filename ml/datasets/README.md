# ml/datasets 数据集总索引

> 这里存放 `ml/` 离线训练与评估用的数据集（L3 派生层，图片均不入 Git；本 README 与 `data/state-dataset-v4-curation.csv` 等人工资产例外）。
> 权威数据资产总账见 [`docs/data-inventory.md`](../../docs/data-inventory.md)，当前主线与结论见 [`docs/plan.md`](../../docs/plan.md) §4 与 [`docs/specs/2026-12-18-dataset-v4-design.md`](../../docs/specs/2026-12-18-dataset-v4-design.md)。

## 当前用哪个

- **最新实验数据集为 `gecko-state-v10/`**。共 331 张，沿用 v9 验证集和测试集。验证集选中的 v10g-s43 测试判对 28/38，保留 v9g-s44 候选和 v2 默认。详见 [实验记录](../../docs/specs/2026-12-18-dataset-v4-design.md#12-v10-人工审核增量实验)。
- **人工真值基线：`gecko-state-v9/`**（2026-12-28 用户逐张审完 v8 全部 258 张后构建：37 张改标签，7 张 `drop` 与 2 张 `unsure` 剔除，保留 249 张；每张 train/valid/test 归属与 v8 相同，无跨 split 泄漏）。历史固定划分网图整理版为 `gecko-state-v8/`。
- **v9 人工真值上的干净候选：`gecko-state-v9g-s44.onnx`**（温和增强 gentle + 人工真值 v9 训练）：v9 test 按服务端 0.6 门槛判对 30/38（FP 4 / FN 3 / unknown 1），优于 v2（25/38，误报 11）与 v7（29/38）；同一张照片经树莓派摄像头翻拍的 10 帧中判蜕皮 10 帧。**尚未切换默认部署（仍 v2）**，待真实饲养箱验证。
- **v8 固定测试集的历史候选：`gecko-state-v7.onnx`**（v7 训练集，未训练过 v8 固定 test；v8 test 0.9231，valid 0.8108）；exp03（v7 train）valid 0.8919 / test 0.8974；v8 三个种子模型 test 0.7436–0.8718，未超过 v7；默认部署仍为 v2。
- **v4b / v5 / v6 在 v7/v8 上的分数已被跨版本划分泄漏污染，不可作为模型优劣依据**（v8 起 valid/test 固定）。
- 训练 / 更新守宫检测器：用 `gecko-det/`（单类别 `gecko` 框，YOLO 格式）。
- `gecko-state/`、`gecko-state-v2/`、`gecko-state-v3/` 是历史版本，**不要用于新训练或汇报新指标**；`gecko-state-v4/`–`v7/` 保留用于对比迭代过程。

## 文件夹一览

| 文件夹 | 内容 | 规模 | 状态 | 说明 |
|---|---|---|---|---|
| `gecko-det/` | 守宫检测数据集（YOLO segmentation/bbox 转换后的单类 `gecko`） | 1120 图 / 1124 框（train 659、valid 349、test 112） | ✅ 现行检测器训练集 | `train/ valid/ test/` 下为 `images/` + `labels/`，根目录 `dataset.yaml` + `stats.json` |
| `gecko-state/` | 状态分类 **v1**（gecko1 原始派生） | 1120 图：normal 845 / shedding 275 | ❌ 已作废 | v2 完全覆盖；仅作历史基线，不要训练 |
| `gecko-state-v2/` | 状态分类 **v2**（v1 + 88 张人工复核网络图） | 1208 图：train 575/172、valid 258/91、test 80/32 | ⚠️ 历史 / 旧默认模型训练集 | 存在跨划分近重复、38 张病伤图混入 normal、大量非目标物种与物种-标签混杂；**当前默认部署模型仍是 v2 训练产物，但不再作为新数据集基线** |
| `gecko-state-v3/` | 状态分类 **v3**（v2 + 298 张弱模型硬门控伪标签） | 1506 图：train 627/418、valid 258/91、test 80/32 | 🧪 实验，未部署 | 弱模型标签导致精确率下降（正常日约每 10 天误报 1 次）；不要使用 |
| `gecko-state-v4/` | 状态分类 **v4（P48 清理版）** | 244 图：train 99/73、valid 21/15、test 21/15 | ✅ 候选数据集（v4b 模型训练用） | 只保留豹纹 / 肥尾守宫；按 base/SHA-256/dHash ≤ 8 分组去重、分组隔离划分；剔除 abnormal / 非目标物种；`manifest.csv` + `stats.json` + `dataset_card.md` + `README.md`；存在 Bilibili 视频级跨 split 泄漏，v5 已修复 |
| `gecko-state-v5/` | 状态分类 **v5（P48 续整理版）** | 260 图：train 124/58、valid 26/13、test 26/13 | ✅ 候选数据集 | v4 基础上去掉 45 张非目标 / 不清晰 v2 图和 7 张不清晰采集图，新增 86 张人工复核候选；分组加入 Bilibili 视频 ID，禁止同视频跨 split；保留了 9 张后来确认非目标 / 不清晰图 |
| `gecko-state-v6/` | 状态分类 **v6（P48 续整理 2）** | 251 图：train 119/56、valid 26/12、test 26/12 | ✅ 候选数据集 | v5 基础剔除 9 张确认非目标 / 标签不清晰 test/valid 图；校验通过；v6 测试集 v5 0.9474 / v4b 0.9211 / v6 0.8158 / v2 0.6316 |
| `gecko-state-v7/` | 状态分类 **v7（P48 续整理 3）** | 247 图：train 115/58、valid 24/13、test 24/13 | ✅ 固定划分基线 | v6 基础继续复核 agent_v5 新样本：剔除 `v5-N113`、`v5-N024`、`v5-N119`；纠正 `v5-N013`、`v5-N004`、`v5-N134`、`v5-N115` 为 shedding；v8 固定沿用其 valid/test |
| `gecko-state-v8/` | 状态分类 **v8（P48 续整理 4，固定划分）** | 258 图：train 121/61、valid 24/13、test 24/15 | ✅ **历史固定划分基线** | 固定沿用 v7 valid；test = v7 test 修正 `v5-N001` 及近重复组为 shedding、剔除 `col-S4-11`、新增 3 张未见 test 候选（`v8-T051`、`v8-T038`、`v8-T018`）；新增 12 张 Top80 人工复核候选（5 shedding / 7 normal）；校验通过；固定 test 干净评估：v7 0.9231、exp03 0.8974、v8 最佳 0.8718 |
| `gecko-state-v10/` | 状态分类 **v10（已审增量）** | 331 图，训练 140/120、验证 25/8、测试 24/14 | 已复测 | `ml/build_state_dataset_v10.py` 读取统一审核表和疑点清单，另存快照；验证集和测试集逐文件沿用 v9 |

## 各状态数据集的文件布局

`gecko-state*` 数据集结构一致：

```text
gecko-state-v4/
├── train/{normal,shedding}/*.jpg
├── valid/{normal,shedding}/*.jpg
├── test/{normal,shedding}/*.jpg
├── manifest.csv      # v4 有：逐图来源、标签来源、分组、尺寸、dHash
├── labels.json       # 类别顺序 + 输入尺寸（服务端读取）
├── stats.json        # 数量、数据源、剔除统计、dataset_hash
├── dataset_card.md   # v4 有：口径、清洗步骤、已知限制
└── README.md
```

## 数据来源与人工资产（L1，不要删除）

| 路径（相对仓库根） | 说明 | 保护级别 |
|---|---|---|
| `data/raw/gecko1/` | Roboflow `gecko_1` 原始导出：1163 图 + 标注，3 类 | 不可再生，只读 |
| `data/collected/` | 网络 / 视频抓取原图 780 张 | 不可再生，只读 |
| `data/collected_crops/` | 检测器裁剪 + manifest；`review.csv` 325 条人工复核 | `review.csv` 人工资产入库 |
| `data/state-dataset-v4-curation.csv` | P48 v4 人工整理清单：264 条候选（v2 目标子集 + 采集人工复核） | 已入库，v4 重建输入 |
| `data/state-dataset-v5-curation.csv` | P48 v5 人工整理清单：298 条候选（v4 清单剔除误筛 / 不清晰项 + 新增 86 条采集人工复核） | 已入库，v5 重建输入 |
| `data/state-dataset-v6-curation.csv` | P48 v6 人工整理清单：289 条候选（v5 清单剔除 9 张非目标 / 标签不清晰图） | 已入库，v6 重建输入 |
| `data/state-dataset-v7-curation.csv` | P48 v7 人工整理清单：286 条候选（v6 清单剔除 3 张非目标 / 不清晰图并纠正 5 条，其中 1 组冲突丢弃） | 已入库，v7 重建输入 |
| `data/state-dataset-v8-curation.csv` | P48 v8 人工整理清单：297 条候选（v7 清单 + v8 标签修正 + 12 张未用 Top80 候选） | 已入库，v8 重建输入 |

## 模型对应关系

| 模型文件 | 训练数据集 | 状态 |
|---|---|---|
| `ml/models/gecko-det.onnx` | `gecko-det` | 现行检测器 |
| `ml/models/gecko-state-v2.onnx` | `gecko-state-v2` | **当前默认部署**（`SHEDGUARD_STATE_MODEL` 未切换） |
| `ml/models/gecko-state-v3.onnx` | `gecko-state-v3` | 实验，未部署 |
| `ml/models/gecko-state-v4b.onnx` | `gecko-state-v4` | 历史候选；**跨版本对比分数因旧划分泄漏失效**，勿引用 |
| `ml/models/gecko-state-v5.onnx` / `v5a.onnx` | `gecko-state-v5` | 历史候选；跨版本泄漏导致旧对比虚高，勿引用 |
| `ml/models/gecko-state-v6.onnx` | `gecko-state-v6` | 历史候选；跨版本泄漏导致旧对比虚高，勿引用 |
| `ml/models/gecko-state-v7.onnx` | `gecko-state-v7` | **v8 固定测试集的历史候选**：v8 固定 test 0.9231（36/39）、valid 0.8108；exp03（v7 train）valid 0.8919 / test 0.8974；未替换默认 |
| `ml/models/gecko-state-v9g-s44.onnx` | `gecko-state-v9` | 保留候选，固定测试判对 30/38 |
| `ml/models/gecko-state-v10g-s43.onnx` | `gecko-state-v10` | 验证集选中，固定测试判对 28/38，未部署 |

## 重建命令

```powershell
# 检测集
.\.venv\Scripts\python.exe ml\prepare_detection_dataset.py
# 状态分类 v4（唯一推荐；读取 data/state-dataset-v4-curation.csv）
.\.venv\Scripts\python.exe ml\build_state_dataset_v4.py
# 状态分类 v8（最新整理；固定沿用 v7 valid/test；读取 data/state-dataset-v8-curation.csv）
.\.venv\Scripts\python.exe ml\build_state_dataset_v8.py
# 训练 v8 候选（其余参数见 ml/README.md）
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v8 --dataset ml\datasets\gecko-state-v8 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005 --freeze-backbone
```

> 数据集与模型均在 `.gitignore` 中，仓库只保留构建脚本、人工清单与文档；换机后按上述命令从 L1 资产重建。不要删除 `data/raw/gecko1/`、`data/collected/`、`data/collected_crops/review.csv` 与 `data/state-dataset-v4-curation.csv`。
