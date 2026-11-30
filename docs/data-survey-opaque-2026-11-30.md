# 蒙白期（蜕皮前发白）数据集调研 · 2026-11-30

> 目的：找「守宫蒙白 / 蜕皮前」的公开标注数据，用来把两态分类器扩成三态。
> 方法：直接调各平台公开 API（不登录），Roboflow Universe 经只读渲染代理访问。
> 结论先说：**没有。** 全球公开数据集里不存在「蒙白期」这个类别的标注数据。

## 一、平台逐个结论

| 平台 | 怎么查的 | 结果 |
|---|---|---|
| **Roboflow Universe** | 关键词 `gecko shedding` / `leopard gecko` / `opaque` / `pre-shed` / `class:shedding` 等 15 组，经只读渲染抓取搜索结果与项目页 | **无**。命中的是：`gecko-breeds`（品种分类）、`snow-shedding`（雪，气象）、`vortex-shedding`（流体）、`pipe-cutter`（管道腐蚀）。没有任何项目带 `opaque` / `pre-shed` / `蒙白` 类 |
| **HuggingFace Datasets** | API `search=` 8 个关键词 | **无**。`gecko` 命中的全是 LLM（Gecko-7B）、游戏数据、机器人仿真 |
| **Kaggle** | API `datasets/list` 12 个关键词 + 数据集详情页 | **无蜕皮标注**。有两份「守宫图片」：`mcurzi/gecko-28000`（2.8 万张、8.17 GB、标签 `gecko-pretrain`，无说明）与 `vencerlanz09/reptiles-and-amphibians-image-dataset`（1.4 亿字节，物种分类） |
| **Zenodo** | API 3 个关键词 | **无**。命中的是分类学论文插图与无关预印本 |
| **Dryad** | API 3 个关键词 | 有一份相关研究数据：`10.5061/dryad.zgmsbcchd`（「The role of ecdysis in repair of an attachment system」），但是**实验测量数据**，不是图像集 |
| **Figshare** | API 3 个关键词 | **无** |
| **Google Dataset Search** | `gecko shedding dataset` | 只找到 **1 份**，就是我们已在用的 Roboflow `Gecko_1` |
| **OpenAlex（论文）** | 3 个关键词 | 只有论文，没有数据集；且没有一篇做「蜕皮前视觉识别」 |
| **GitHub** | API 3 个关键词 | 只有宠物记录 App（Gecko-Care、gecko-log、geckohub），无数据 |
| **iNaturalist** | 观察数 + 观察字段 | 豹纹守宫 **3,246** 条带照片观察、睑虎科 **9,234** 条；**没有蜕皮字段**，全文搜 `shedding` 只有 10 条，且多是文字描述 |

## 二、为什么找不到（结构性原因）

1. **蒙白只持续 1–2 天**，而数据集是按「类别」收集的。爱好者会拍下那一两天，但不会凑成「带标注的蒙白集」上传到 Kaggle——没有动机，也没有工具。
2. **公开数据集以「识别物种 / 检测物体」为主**。蜕皮是**状态**，不是物种；平台没有「状态数据集」这个品类。
3. **Roboflow 上唯一相关的 `Gecko_1`（我们已在用）标的是「皮正在掉」**，不是「皮还完整、只是发白」。这两者在视觉上差一个量级。
4. 蛇类玩家有大量「in blue / blue phase」照片，但同样**没有成型数据集**（Kaggle 搜 `snake blue phase` 零结果）。

## 三、仍然可用的三条路（不需要自己养）

### 路径 A：iNaturalist 挖掘（最现实）

- 规模：豹纹守宫 3,246 条带照片观察、睑虎科 9,234 条；全部公开、许可多为 CC-BY-NC。
- 做法：批量取缩略图 → 现检测器裁出守宫 → 现分类器打分 → 挑「白度偏高但置信度中等」的图 → **人工逐张确认是否蒙白**。
- 成本：一次脚本 + 我逐张看图标注；预计能从几千张里捞出几十张真蒙白。
- 限制：多为野外/上手照，不是饲养箱固定机位；许可 CC-BY-NC，只能内部验证，不能进对外交付物。

### 路径 B：Kaggle `gecko-28000` —— **已排除（不是图片集）**

- 2026-11-30 实际下载核验：该数据集（`mcurzi/gecko-28000`）里只有 4 个条目——
  `modelo_511m_pre.pt`、`modelo_511m_pre_chkpnt.pt`（合计约 7 GB 的模型权重）、
  一个 tokenizer `tokenizador_36k.json`，以及一个西班牙语的 511M 模型预训练脚本。
- **没有任何守宫图片**。「28000」指的是训练步数/规模，不是图片数量。
- 结论：这条路作废，不是许可问题，是根本没有图。上一轮按名字判断为「2.8 万张图」是错的，已在此更正。


### 路径 C：自己的 Roboflow 账号内搜

- `app.roboflow.com` 的搜索需要登录，我这边无法代查。
- 你登录后在 Universe 搜 `opaque` / `pre-shed` 若发现项目，把链接发我，我按 `Gecko_1` 的流程 fork → 导出 → 评估。

## 四、结论与建议

- **不要等公开数据集**。三态（蒙白）的数据只能靠「挖 + 人工确认」或自采。
- **优先级**：路径 A（iNat）> 路径 C（用户自查 Roboflow）；路径 B 已排除（下载核验后确认不是图片集）。
- 判定标准不变：**至少 150 张真蒙白**才值得训三态；不到这个量，训出来也是过拟合。
- 在拿到 150 张之前，产品叙事保持现在的口径：**只承诺「正在蜕皮」，不承诺提前预警**（`docs/demo.md` 已写）。

## 五、复现

本次调研全部用公开 API，脚本在 `.tmp`（不入库）：`dataset_probe.py`（HF/Kaggle/Zenodo/PWC/OpenAlex/iNat）、`roboflow_search.py`（Universe 关键词）、`roboflow_class_search.py`（类名搜索）、`dataset_probe2.py`（Kaggle 详情 / iNat 字段）、`dataset_probe3.py`（Dryad/Figshare/Google DS）、`dataset_probe4.py`（蛇类与规模）。

## 六、已产出第一批候选（2026-11-30）

新增 `server/scripts/mine_opaque.py`：iNat 取图 → 检测器裁守宫 → 分类器 + 白度打分 → 排序 → 拼图 + 审阅表。

第一轮跑（300 条豹纹守宫观察）：

- 下载 300 张，检出守宫 225 张，保留 120 张候选（过滤：检测把握 < 0.5 或主体占比 < 6% 的丢掉）。
- 输出在 `data/opaque_review/`：`candidates/`（120 张裁剪图）、`sheets/`（6 张拼图，每张 20 格）、`review.csv`（含许可与指标）、`review.md`（审阅说明）。
- 排序按「白度」优先，所以**白化 / 暴雪等浅色基因会排在最前面**——它们不是蒙白，需要人眼剔除。这正是「人工确认」不可避免的地方。

Kaggle 路径现状：匿名下载返回 **404**，必须登录。已在 `data/opaque_review/kaggle_drop/README.txt` 写好两条取数方式（浏览器下载解压 / 提供 kaggle.json）；拿到图后同一条脚本 `--dir` 即可分析。

