# ml

蜕皮识别的离线部分。这里训两个模型，它们职责不同、可以各自独立迭代：

| 模型 | 任务 | 产物 | 服务端配置 |
|---|---|---|---|
| 检测器 | 守宫在画面里的哪个位置 | `ml/models/gecko-det.onnx` | `SHEDGUARD_DETECTOR_MODEL` |
| 状态分类器 | 裁剪出的守宫处于哪个蜕皮阶段 | `ml/models/gecko-state-v2.onnx` + `.labels.json`（**当前默认部署**）；候选 `gecko-state-v4b.onnx` 见 P48 一节 | `SHEDGUARD_STATE_MODEL` |

分开训的理由：状态定义会反复调整（先是「蜕皮中」，后来加了「蒙白」，将来可能还要分「卡皮」），而「守宫在哪」这个任务半年不用动。捆在一个模型里，每改一次状态定义就要重训一次检测器。

## 检测器：为什么只训「守宫在哪」

公开数据 `capstone-habql/gecko_1`（1,163 张）有三个类别：`gecko`、`gecko-shedding`、`gecko-abnormal`。后两个是**状态**标签，不是物体标签，而且分布有严重偏差：

- 短边 < 400px 的图占 90.9%，且其中绝大多数是网络图库缩略图；
- 蜕皮标注几乎全部落在高分辨率摄影棚微距图上（蜕皮组平均 451,295 像素，非蜕皮组 69,863 像素）；
- 直接训三分类，模型会学到「白背景 + 高清 = 蜕皮」，而不是「体表变白 = 蜕皮」。

所以检测器只保留 `gecko` 类，任务收敛成单类别检测。状态判断交给下游的分类器与 `server/` 的信号层。

## 安装依赖

训练依赖与服务端分开：`ml/requirements.txt` 有 torch、torchvision、ultralytics，体积大、有 GPU 绑定，不进服务端部署。服务端只装 `server/requirements.lock`。

```powershell
# 在仓库根目录
.\.venv\Scripts\python.exe -m pip install -r ml\requirements.txt
```

训练走 GPU 时要注意：PyPI 上的 Windows `torch` 是**纯 CPU 版**（版本号带 `+cpu`，`torch.cuda.is_available()` 返回 `False`）。必须从 PyTorch 官方源装 CUDA 版：

```powershell
.\.venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cu130 `
    "torch==2.14.1+cu130" "torchvision==0.29.1+cu130"
```

`cu130` 通道当前最高只到 `torch 2.14.1`，比 PyPI 的 `2.15.0` 低一个次要版本，`ultralytics` 兼容。wheel 约 2.5 GB，装之前先确认磁盘与网络。

`ultralytics` 会连带装 `opencv-python`（带 GUI 版），覆盖服务端要的 `opencv-python-headless`。两者提供同一个 `cv2` 模块，服务端只用到 `imdecode`/`cvtColor`，功能不受影响。

## 检测器：构建数据集

```powershell
# 在仓库根目录
.\.venv\Scripts\python.exe ml\prepare_detection_dataset.py
```

输入 `data/raw/gecko1/`（YOLOv8 分割格式），输出 `ml/datasets/gecko-det/`：

- 分割多边形转成外接矩形框；
- 只保留 `gecko` 类，蜕皮与异常标注行丢弃；
- 面积占比 < 1% 或短边 < 24px 的框丢弃（这些框在 640 输入下会缩到不足 2 像素）；
- 没有合法框的图整张丢弃。

本次结果：1,120 图 / 1,124 框，丢弃 43 张（都是只标了蜕皮、没标守宫本体的图），面积占比中位数 0.53。产物里有 `stats.json` 记录这些数字与 `dataset_hash`。

## 检测器：训练

```powershell
# 训练进程会用 multiprocessing 建命名管道，DSH 沙箱的 workspace-write 模式下
# 会报 PermissionError: [WinError 5]，必须以完整权限运行。
$env:MPLCONFIGDIR=".tmp\mpl"                 # 默认写到 C:\Users\...\.matplotlib，沙箱只读
$env:YOLO_CONFIG_DIR=".tmp\ultralytics"
$env:TEMP=".tmp"; $env:TMP=".tmp"

.\.venv\Scripts\python.exe ml\train_detector.py --epochs 50 --batch 16
```
产物：

| 路径 | 说明 |
|---|---|
| `ml/runs/gecko-det/weights/best.pt` | 训练权重 |
| `ml/models/gecko-det.onnx` | 给服务端加载，配 `SHEDGUARD_DETECTOR_MODEL` |
| `ml/runs/gecko-det/summary.json` | 测试集 precision / recall / mAP 与训练参数 |

验收线：`mAP50 ≥ 0.85`。单类别、构图简单，低于这个值优先怀疑数据转换而不是模型。

`ml/datasets/`、`ml/runs/`、`*.onnx`、`*.pt` 都在 `.gitignore` 里，不进仓库。模型不入库是因为重训只要几分钟，而 12 MB 的二进制文件放进 Git 只会拖慢克隆。

## 检测器：训练结果（2026-11-02）

RTX 5070 上 50 个 epoch 用了 **3.6 分钟**，`yolov8n.pt` 微调，`imgsz=640`、`batch=16`、`seed=42`、`patience=20`，实际跑满 50 轮未触发早停。

| 划分 | 图片 | 实例 | Precision | Recall | mAP50 | mAP50-95 |
|---|---|---|---|---|---|---|
| valid | 349 | 350 | 0.912 | 0.914 | 0.946 | 0.586 |
| test | 112 | 114 | 0.850 | 0.868 | **0.902** | 0.578 |

测试集 `mAP50 = 0.902`，通过验收线。导出 ONNX 12.2 MB，服务端 `OnnxDetector` 直接加载，拿测试集真图跑 8 张全部检出（置信度 0.63–0.92，框面积占比 0.15–0.85）。

valid 比 test 高 4.4 个点。数据只有 1,120 张、来源又杂，这个差距在噪声范围内，但还是说明**未见过的构图会掉点**——真实机位下会掉得更多，因为一张红外图都没训过。

## 状态分类器：构建数据集

```powershell
# 在仓库根目录
.\.venv\Scripts\python.exe ml\build_state_dataset.py
```

输入同样是 `data/raw/gecko1/`，输出 `ml/datasets/gecko-state/{train,valid,test}/{normal,shedding}/`。

标签规则：图里有 `gecko` 框、没有 `gecko-shedding` 框 → `normal`；两者都有 → `shedding`；只有蜕皮框没有本体框 → 丢弃（定位不到本体，裁不出图）。裁剪取面积最大的 `gecko` 框并外扩 8%，短边 < 24px 的丢弃。

本次结果：`normal` 845 张、`shedding` 275 张（train 507/152、valid 258/91、test 80/32），丢弃 43 张。产物 `labels.json` 记录类别顺序与输入尺寸——**服务端从它读类别，不硬编码**。

## 状态分类器：训练

```powershell
$env:TORCH_HOME=".tmp\torch"      # 权重缓存放仓库内，避免写用户目录被沙箱拒绝
$env:TEMP=".tmp"; $env:TMP=".tmp"

.\.venv\Scripts\python.exe ml\train_state_classifier.py --arch resnet18 --epochs 15
```

`--arch` 支持 `resnet18`（45 MB ONNX，当前默认）与 `mobilenet_v3_small`（约 10 MB，精度略低）。训练用类别频率加权交叉熵（`shedding` 权重约为 `normal` 的 2 倍），评估只做 `Resize` 不做中心裁剪——服务端也是整图缩放，两边必须一致。

导出后会自动把 torch 写出的 `.onnx.data` 内联回单个 `.onnx`，服务端只需管一个文件。

## 状态分类器：训练结果（2026-11-04）

RTX 5070 上 15 个 epoch 约 2 分钟，`resnet18` ImageNet 预训练微调，`imgsz=224`、`batch=32`、`lr=1e-3`、`seed=42`、余弦退火。

| 指标 | 数值 |
|---|---|
| 验证集最好准确率 | 0.9255 |
| 测试集准确率 | 0.9107 |
| `normal` | precision 0.9167 / recall 0.9625（80 张） |
| `shedding` | precision 0.8929 / recall 0.7812（32 张） |

早前用简单增强跑的一次探路是 93.75%，这里低 2.7 点——训练配置不同（加了 `RandomResizedCrop`、颜色抖动与余弦退火），不是同一条件下的退化。没有针对这批数据继续调参：它本来就不是产品数据，调出来的数字没有意义。

服务端集成验证：`OnnxStateClassifier.from_path` 直接加载 44.8 MB 的 `gecko-state-v2.onnx`，真图端到端冒烟里 5 张蜕皮图 4 张判对（置信度 0.997–1.0），1 张置信度 0.513 被降级为 `unknown`，3 张正常图全对。

## 状态分类器：并入网络复核数据（gecko-state-v2，2026-11-11）

把 `docs/data-search-2026-11-09.md` 记录的 343 张网络图逐张复核后，挑出可信的并入训练集，产出 `gecko-state-v2` 并重训，验证「加网络数据到底有没有用」。整条链路是四个脚本：

```powershell
# 1) 跑检测器裁剪 + 自动打标 + dHash（产物在 data/collected_crops/，已 gitignore）
$env:PYTHONPATH="server\src"
.\.venv\Scripts\python.exe ml\curate_collected.py
# 2) 近重复聚类 + 生成拼图 data/collected_crops/sheets/sheet_XX.jpg 供人工看
.\.venv\Scripts\python.exe ml\dedup_collected.py
# 3) 人工逐张判定写进 data/collected_crops/review.csv
.\.venv\Scripts\python.exe ml\review_collected.py
# 4) 只把复核通过的并入 train，测试集保持原样，产出 gecko-state-v2
.\.venv\Scripts\python.exe ml\build_state_dataset_v2.py
# 5) 用 --dataset 指向 v2 重训
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v2 --dataset ml\datasets\gecko-state-v2 --epochs 15
```

**复核结论（关键事实）**：343 张 → 近重复聚类 325 簇 → 人工只留下 **88 张（normal 68 + shedding 20）**，其余 237 簇丢弃。丢弃主因是物种不对：搜狗那批绝大多数是**睫角守宫、肥尾守宫、睑虎、壁虎科野生种**，以及只有皮屑的特写、远景小目标、空箱/空手、卡通字幕遮挡；还有一批全身奶白无法区分「白化/暴雪基因」与「蒙白」，为不污染类别一律丢弃（这也是 opaque 类仍为零的原因）。

**A/B 对比（测试集均为原始 gecko1 的 80 normal / 32 shedding，未掺入任何网络图）**：

| 指标 | v1（gecko1） | v2（gecko1 + 88 张复核图，只加 train） |
|---|---|---|
| 测试集准确率 | 0.9107 | **0.9286** |
| `normal` recall（80） | 0.9625 | 0.9750 |
| `shedding` recall（32） | 0.7812 | **0.8125** |
| 验证集最好准确率 | 0.9255 | 0.9427 |

净收益约 +1.8 个点，`shedding` 召回 +3.1 个点，且没有拖累 `normal`。提升不大是因为真正干净可用的新图只有 88 张——网络数据量看着大，能用的是少数。**结论：v2 在留出测试集上优于 v1，部署时把 `SHEDGUARD_STATE_MODEL` 指向 `ml/models/gecko-state-v2.onnx` 即可**（两个模型文件都在 `ml/models/`，`labels.json` 同名，服务端不硬编码类别）。

## 状态分类器：Bing 扩图与 v3（2026-11-13，未部署）

为了回答「再多一点图能不能提升召回」，用 Bing 图片搜索又拉了一批：

```powershell
# 1) 抓图（Bing 异步接口，8 组中英文查询 × 4 页），产物在 data/collected/bing_*/
#    脚本在 .tmp 里，未入库；元数据落 data/collected/_bing_meta.csv
# 2) 重新裁剪 + 自动打标（同 v2 第 1 步）
$env:PYTHONPATH="server\src"
.\.venv\Scripts\python.exe ml\curate_collected.py
# 3) 用置信度硬门控并入 train，产出 gecko-state-v3
.\.venv\Scripts\python.exe ml\build_state_dataset_v3.py
# 4) 重训
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v3 --dataset ml\datasets\gecko-state-v3 --epochs 15
# 5) 按 p(shedding) 扫阈值，对比两个模型的实际工作点
.\.venv\Scripts\python.exe ml\eval_state_thresholds.py
```

**采集与清洗**：元数据 1052 条 → 下载 512 张 → 人工删掉 50 张（重复图、睫角守宫、AI 图、视频封面）→ 再移出 22 张（3D 打印模型、陶土雕塑、扭蛋摆件、游戏截图、图文海报、只有蜕下的皮）→ 剩 **436 张**。

**v3 的标签规则**：不再人工逐张判定，而是用 v1 分类器的概率做硬门控——`p(shedding) ≥ 0.85` 记 shedding、`≤ 0.25` 记 normal，中间灰区（104 张）直接丢掉。最终并入 train **normal 52 / shedding 246**（另有 34 张与现有图 dHash 近重复被剔除），valid/test 原样不动。

**A/B 与阈值扫描（测试集仍为原始 gecko1 的 80 normal / 32 shedding）**：

| 模型 / 阈值 | 测试准确率 | 蜕皮召回 | 蜕皮精确率 | FP / FN |
|---|---|---|---|---|
| v2 @ argmax | 0.9286 | 0.8125 | 0.9286 | 2 / 6 |
| v2 @ p≥0.80 | **0.9464** | 0.8438 | **0.9643** | 1 / 5 |
| v3 @ argmax(0.5) | 0.9018 | **0.9062** | 0.7838 | 8 / 3 |
| v3 @ p≥0.80 | 0.9018 | 0.7812 | 0.8621 | 4 / 7 |

**结论：v3 不部署。** 用弱模型（v1）的预测当新数据的标签，等于把 v1 的判断误差直接写进训练集——召回是上去了（0.8125 → 0.9062），但精确率掉到 0.78，意味着正常日里约每 10 天就有 1 天误报。v2 那 88 张是人工逐张看的，虽然少，但标签干净。

**顺带得到的可用结论（阈值）**：v2 在 `p(shedding) ≥ 0.80` 时测试准确率 0.9464、精确率 0.9643 都优于默认 argmax，说明「提醒线」比「分类 argmax」更适合往上提一点。但 P22 已证明模糊越重置信度越高，这条规则在退化图上传不住，所以**暂不改服务端默认值**，等真实机位数据再定（见 `docs/plan.md` §7）。

## 输入质量门：标定与验收（P35，2026-11-25）

服务端的输入质量门有四条判据（太糊 / 太暗 / 过曝 / 没拍到守宫），阈值全部由 `ml/eval_quality_gate.py` 标定，不是拍脑袋定的：

```powershell
$env:PYTHONPATH="server\src"
$env:PYTHONIOENCODING="utf-8"
# 全量：349 张 × 9 档退化 ≈ 3141 次推理，约 11 分钟
.\.venv\Scripts\python.exe ml\eval_quality_gate.py --out .tmp\qg_full.json
# 先跑 24 张看看通不通（约 47 秒）
.\.venv\Scripts\python.exe ml\eval_quality_gate.py --limit 24 --json-only
```

脚本会做三件事：①按 9 档退化（`baseline`/`blur-3,5,7`/`bright-0.6,1.2`/`glare-strong`/`combo`/`frame-640`）跑真检测器 + 真分类器，记录每张图的四项质量指标与预测；②在 baseline 上扫 `sharpness` 单门阈值，报告「干净图误杀率 / 各档拦截率」；③把实测数字与 `docs/specs/2026-11-25-input-quality-gate-design.md` §5 的基线逐项对照（比率 ±0.02、漏检 ±1 张、p50 相对 ±2%），全部一致才算复现成功。实测 27 项全一致。

**两条当时被实测否掉的候选**：

- **主体占比门**：原本想加「守宫占画面至少多少」，但检测器会把框撑满画面，baseline 的 p05 已经 0.549，任何退化档几乎不变 → 没有判别力，砍掉。
- **`L* ≥ 80` 当过曝指标**：浅色品系（白化、暴雪）大片高亮，baseline 的 max 到 0.619，会把好图误杀 → 换成「任一通道 ≥250 的像素占比」，baseline p95 只有 0.053。

**必须记住的一条结论：门不会提高模型准确率。** 按档比较「被门拒掉」与「通过门」两组的模型错误率，多数档位被拒组反而更低（blur-7：被拒 11.6% vs 通过 21.2%）。原因是糊图让模型塌缩到预测 `normal`，而 `normal` 占数据 74%，被拒那批里多数真的是 normal。所以它的价值是「看不清时拒绝发言」，验收只能写成行为断言。

## P48：数据集 v4 重整理与候选模型 gecko-state-v4b（2026-12-18）

用户实测临时检测网页后反馈准确率不行。审计 `gecko-state-v2`（1208 张）发现：精确重复 8 组 16 张（3 组跨 split）、Roboflow 同源 base 重复 27 组 54 张（9 组跨 split）、dHash ≤ 8 有 42 对（22 对跨 split）；845 张 normal 中 38 张原图带 `gecko-abnormal` 标注；CLIP 零样本物种筛查 + 人工抽检显示 normal 中约 46/913、shedding 中约 61/295 是目标物种（豹纹 / 肥尾守宫），其余为变色龙、鬣蜥、鬃狮蜥等，存在**物种与标签混杂**；v2 自评 test 0.9375，但 47 个错误中 35 个为 normal→shedding，旧测试集目标物种 11 张上仅 0.7273。

重整理方案见 `docs/specs/2026-12-18-dataset-v4-design.md`，产物：

```powershell
# 1) 构建 v4（读取已入库的 data/state-dataset-v4-curation.csv；不修改 L1 与 v1/v2/v3）
.\.venv\Scripts\python.exe ml\build_state_dataset_v4.py
# 2) 训练候选（旧训练配置 / 强增强 / 强增强 + 冻骨干）
$env:TORCH_HOME=".tmp\torch"; $env:MPLCONFIGDIR=".tmp\mpl"; $env:TEMP=".tmp"; $env:TMP=".tmp"
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v4 --dataset ml\datasets\gecko-state-v4 --arch resnet18 --epochs 15
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v4a --dataset ml\datasets\gecko-state-v4 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v4b --dataset ml\datasets\gecko-state-v4 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005 --freeze-backbone
```

`gecko-state-v4`：244 张（train 99 normal / 73 shedding、valid 21/15、test 21/15），来源为 v2 目标子集 93 张 + 采集裁剪图人工复核 151 张；按 base / SHA-256 / dHash ≤ 8 分组去重，禁止同组跨 split；剔除病伤、非目标物种与标签冲突组；`manifest.csv` / `stats.json` / `dataset_card.md` 使用相对路径。数据集目录总索引见 [`ml/datasets/README.md`](datasets/README.md)，v4 目录内另有 `README.md` 快速说明与 `verification.json`（完整性校验：244 张、0 重复 / 近重复 ≤8、hash 一致）。

| 模型 | v4 干净测试集（36 张） | normal P / R | shedding P / R | valid 准确率 |
|---|---|---|---|---|
| v2（旧默认） | 0.7222 | 0.923 / 0.571 | 0.609 / 0.933 | 0.8056 |
| v4 基线 | 0.7778 | 0.810 / 0.810 | 0.733 / 0.733 | 0.6944 |
| v4a 强增强 | 0.7778 | 0.741 / 0.952 | 0.889 / 0.533 | 0.7500 |
| **v4b 强增强 + 冻骨干** | **0.8611** | **0.944 / 0.810** | **0.778 / 0.933** | **0.8611** |

- `v4b` 是当前最佳候选：在 v4 干净测试集比 v2 高 13.9 个百分点，normal 误报明显减少；旧测试集 112 张（含大量非目标物种与旧泄漏）上 v4b 为 0.7857、v2 为 0.9375，不能与 v4 测试集直接比较，仅作连续性记录。
- 用户 3 张测试图：v2 把黄色守宫图 `090011...` 判成 shedding 0.9988，v4b 改判 normal 0.9956；白底图 `085932...` 仍先被服务端质量门判 `overexposed`（属于质量门阈值问题，不是分类器）。
- **默认部署仍为 `gecko-state-v2`**（未改 `SHEDGUARD_STATE_MODEL`）；v4b 需用户用真实饲养箱照片确认后再决定切换。真实机位数据仍为 0（P48-D）。
- `ml/train_state_classifier.py` 新增 `--augment strong`、`--label-smoothing`、`--weight-decay`、`--freeze-backbone` 选项；summary 内路径改为相对路径。ONNX 导出在本机沙箱下会因清理 `ml/models/` 临时外部权重目录报 `PermissionError`，导出步骤需完整权限（训练本身无需）。

> **跨版本评估修正（2026-12-18）**：v8 固定 split 审计发现，v4→v7 每次重建都重新随机划分，后一版 test 的部分图片曾出现在前一版模型训练集中（v4b/v5/v6 与 v7 valid+test 分别重叠 33/49/32 张）。因此下面 v5–v7 小节的“跨版本模型对比”分数（如 v5/v6 在 v7 test 0.9730）是**泄漏污染后的虚高值**，已作废，仅保留为迭代历史记录；干净对比以「v8 固定划分评估」为准。

### P48 续整理：gecko-state-v5（2026-12-18）

v4 进一步审计发现 Bilibili 同一视频多帧跨 split 泄漏（4 个视频），且 v2 来源中仍混入 CLIP 误判的变色龙 / 野生壁虎等非目标图。v5 处理：

- 人工复核 v4 的 93 张 v2 来源图，剔除 45 张非目标 / 不清晰 / 带水印图（保留 50 张：normal 15 / shedding 35）；
- 剔除 7 张不清晰采集图，从剩余 319 张未复核采集候选经 CLIP + 人工拼图复核新增 86 张（normal 79 / shedding 7）；
- 分组新增 Bilibili 视频 ID：同视频帧归同组，丢弃 1 个标签混合视频组（`BV1dW411o7zD`）；按组分层重划 train/valid/test；
- 产物 `ml/datasets/gecko-state-v5/`：**260 张**（train 124/58、valid 26/13、test 26/13），`manifest.csv` / `stats.json` / `dataset_card.md` / `verification.json`；无 SHA 重复、无跨 split 视频泄漏、无标签冲突；人工清单 `data/state-dataset-v5-curation.csv`。

```powershell
.\.venv\Scripts\python.exe ml\build_state_dataset_v5.py
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v5 --dataset ml\datasets\gecko-state-v5 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005 --freeze-backbone
.\.venv\Scripts\python.exe ml\train_state_classifier.py --name gecko-state-v5a --dataset ml\datasets\gecko-state-v5 --arch resnet18 --epochs 30 --augment strong --label-smoothing 0.05 --weight-decay 0.0005
```

| 模型 | v5 干净测试集（39 张） | normal 召回 / shedding 召回 |
|---|---|---|
| v4b（现有最佳候选，未用 v5 训练） | **0.8462** | 0.808 / 0.923 |
| v5（强增强 + 冻骨干） | 0.7692 | 0.808 / 0.692 |
| v5a（强增强非冻结） | 0.6667 | 0.846 / 0.308 |
| v2（旧默认） | 0.6410 | 0.538 / 0.846 |

结论：v5 数据集在物种纯度、视频级防泄漏与样本量上优于 v4，但新增 86 张人工复核标签仍可能含噪声、正常样本偏多，v5 / v5a 候选未超过 v4b；**默认模型仍为 v2，临时检测页仍用 v4b，v5 作为下一轮继续复核与训练的数据基线**。细节见 `docs/specs/2026-12-18-dataset-v4-design.md` §8。

### P48 续整理：gecko-state-v6（2026-12-18）

人工复核 v5 的 test / valid 标签后，剔除 9 张已确认非目标或标签不清晰 / 疑似误标的图片：`col-S2-27`（变色龙类）、`col-S3-24`（非目标壁虎）、`col-S2-33`、`col-S4-07`、`col-S4-22`、`col-S4-34`、`col-S5-29`、`v5-N103`、`v5-N126`。其余分组与防泄漏规则继承 v5。

- 产物 `ml/datasets/gecko-state-v6/`：**251 张**（train 119/56、valid 26/12、test 26/12）；人工清单 `data/state-dataset-v6-curation.csv`；交付 `manifest.csv` / `stats.json` / `dataset_card.md` / `verification.json`；校验通过（无 SHA 重复、无跨 split 视频泄漏、无标签冲突）。
- 候选训练：`gecko-state-v6`（强增强 + 冻骨干 30 epoch）：v6 测试集 **0.8158**（normal P/R 0.880/0.846，shedding P/R 0.692/0.750）。

| 模型 | v6 干净测试集（38 张） | normal 召回 / shedding 召回 |
|---|---|---|
| v5（强增强 + 冻骨干，未用 v6 训练） | **0.9474** | 0.923 / 1.000 |
| v4b（现有临时页候选） | 0.9211 | 0.885 / 1.000 |
| v6（强增强 + 冻骨干） | 0.8158 | 0.846 / 0.750 |
| v2（旧默认） | 0.6316 | 0.538 / 0.833 |

结论：清理掉 9 张不清晰 / 非目标测试项后，v5 与 v4b 在 v6 测试集上分别为 0.9474 / 0.9211（38 张样本差异约 2.6%，统计噪声大，不据此直接换默认）；v6 候选本次训练方差偏大。**最新数据集统一用 v6；默认部署仍为 v2，临时检测页仍用 v4b；等真实饲养箱照片到位后再做模型切换评审。**

### P48 续整理：gecko-state-v7（2026-12-18）

继续复核 v6 的 `agent_visual_review_v5` 新样本：

- 剔除 3 张非目标 / 不清晰图：`v5-N113`（冠纹守宫类）、`v5-N024`、`v5-N119`；
- 将 5 张可见翘皮 / 脱皮的图片从 normal 纠正为 shedding：`v5-N013`、`v5-N004`、`v5-N134`、`v5-N115`（以及 `v5-N133` 与近重复组 `v5-N049` 因标签冲突整组丢弃），`label_source=manual_correction_v7`；
- 继承视频 ID / base / SHA-256 / dHash ≤ 8 分组；丢弃 2 个标签冲突组（另一组仍为历史 `BV1dW411o7zD` 视频组）。
- 产物 `ml/datasets/gecko-state-v7/`：**247 张**（train 115/58、valid 24/13、test 24/13）；人工清单 `data/state-dataset-v7-curation.csv`；校验通过（无 SHA 重复、无跨 split 视频泄漏、无标签冲突）。
- 候选训练 `gecko-state-v7`（强增强 + 冻骨干 30 epoch）：valid 0.8649，v7 测试集 **0.8919**（normal P/R 0.880/0.917，shedding P/R 0.846/0.846）。

| 模型 | v7 清洗测试集（37 张） | normal 召回 / shedding 召回 |
|---|---|---|
| v5 / v6 | 0.9730 | 0.958 / 1.000 |
| v4b（临时页候选） | 0.9189 | 0.917 / 0.923 |
| v7（本次候选） | 0.8919 | 0.917 / 0.846 |
| v2（旧默认） | 0.6757 | 0.500 / 1.000 |

结论：**最新数据集统一用 v7**；v7 测试集仅 37 张，1 张约 2.7%，v5 / v6、v4b、v7 之间差距在 1–3 张图，不足以推断稳定模型优劣；**默认部署仍为 v2，临时检测页仍用 v4b**。后续需继续逐张复核新标签并以真实饲养箱数据做最终验证。**（注：本节的跨版本对比数字已被 v8 固定划分审计推翻，见下方「gecko-state-v8」与跨版本评估修正说明。）**

### P48 续整理：gecko-state-v8（固定划分，2026-12-18）

v8 重点不是继续重划，而是**把评估协议固定下来**并补入少量新复核样本：

- 固定沿用 v7 的 valid（37 张，与 v7 完全一致）；test 以 v7 test 为基础，修正 `v5-N001`（及同组近重复 `col-S1-04` / `v5-N002`）normal→shedding，剔除 `col-S4-11`（无明显蜕皮证据），并加入 3 张 v7 未见过的未用 Top80 候选（`v8-T051`、`v8-T038`、`v8-T018`），其余 9 张新候选进 train；
- 新增 12 张均来自未用采集池 Top80 人工复核：5 张 shedding（`T031`、`T038`、`T051`、`T052`、`T073`）+ 7 张 normal（`T018`、`T019`、`T036`、`T037`、`T061`、`T062`、`T080`）；分组仍按 SHA-256 / base / Bilibili 视频 ID / dHash ≤ 8；
- 产物 `ml/datasets/gecko-state-v8/`：**258 张**（train 121/61、valid 24/13、test 24/15）；人工清单 `data/state-dataset-v8-curation.csv`；`verification.json`：valid 与 v7 完全一致、无 SHA 重复、无跨 split 视频泄漏、无标签冲突；`dataset_hash=d02d1d28...`。
- **干净评估（只使用同一 v8 固定 valid/test；每张图均未被相应模型训练过）**：

| 模型（训练数据） | v8 valid（37 张） | v8 test（39 张） | test normal P/R | test shedding P/R |
|---|---:|---:|---|---|
| **v7 模型（v7 train）** | 0.8108 | **0.9231（36/39）** | 0.957 / 0.917 | 0.875 / 0.933 |
| exp03（v7 train，seed123，cv2+TTA） | 0.8919 | 0.8974 | 0.885 / 0.958 | 0.923 / 0.800 |
| v8-s123（v8 train） | 0.8649 | 0.8718 | 0.913 / 0.875 | 0.812 / 0.867 |
| v8-s42（v8 train） | 0.8108 | 0.8462 | 0.821 / 0.958 | 0.909 / 0.667 |
| v8-s7（v8 train） | 0.8108 | 0.7436（TTA 0.8205） | — | — |

- 模型实验子代理在 v7 上跑的 8 组配方（多种子、balanced sampler、部分/全量冻结、阈值 0.30–0.70 扫描）未发现能稳定超过现有 v7 模型的配方：valid 最优 exp03 的 test 低于 v7 模型；valid 扫描出的高阈值在 test 上降低召回，建议保持阈值 **0.5**。
- 结论：**最新数据集统一用 v8；干净评估最佳候选仍是 `gecko-state-v7.onnx`（v8 固定 test 0.9231）**；v8 新增训练数据未带来超过 1 张图的提升，不切换默认模型；建议把临时检测页从 v4b 切到 v7（见交接记录）。v4b/v5/v6 跨版本分数（以及下面 v5–v7 小节中的旧对比）不要引用。
- 数据审计子代理另确认：未用采集池 526 条候选中 Top80 已人工复核并取用 12 条；gecko1 未用 269 条 shedding 候选有 243 条已在 v2、36 条仅皮屑框低优先，39 条 abnormal 不并入；6 张真实上传图无真值且含旧训练图/网图，不能算准确率。

## 已知限制

这些限制对两个模型都成立：

- 训练数据全是可见光，**没有一张红外夜拍图**。装到真机上很可能要用手工标注的几十张真实红外图微调，这是当前最大的未知。
- 物种不纯：数据里有高冠变色龙、豹纹变色龙、安乐蜥、鬃狮蜥，不只是豹纹守宫。对「找到爬宠身体」这个任务是好事（泛化更强），对「豹纹守宫体表特征」没有帮助。
- 数据来自网络，构图、背景、光照与固定机位差异很大。检测框会偏松，信号层的 10% 内缩就是为这种宽松框准备的。

状态分类器额外的问题：

- **蒙白类样本为零**。`gecko-shedding` 标注全是「皮正在掉」的瞬间，没有一张是静止蒙白态。所以现在只能跑二态，而产品真正需要的是蒙白预警——这是整个识别链路最大的缺口。
- 标注语义不纯：漏报的样本里有一张是「绿鬣蜥尾巴缠绷带、残留旧皮」的伤口照，说明这个数据集混进了医疗案例。
- 浅色基因（白化、暴风雪）在红外下是否还能看出蒙白，没有任何资料可依。